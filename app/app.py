from fastapi import FastAPI
from pydantic import BaseModel
from typing import List, Optional, Tuple
import re
import json

app = FastAPI(title="ABAP Declaration Migration for SAP Note 2220005 (Pricing & Condition Technique)")

# Obsolete → New mapping
OBSOLETE_TYPE_MAP = {
    "KONV": "PRCD_ELEMENTS",
    "DZAEHK": "VFPRC_COND_COUNT",
    "DZAEKO": "VFPRC_COND_COUNT_HEAD"
}

# Match declarations (DATA, TYPES, FIELD-SYMBOLS, CONSTANTS and TYPE/LIKE usage)
TYPE_DECL_RE = re.compile(
    r"""\b(?P<full>
        (DATA|TYPES|FIELD\-SYMBOLS|CONSTANTS)     # keyword
        [^.\n]*?                                  # variable name etc.
        \b(TYPE|LIKE)\b                           # TYPE or LIKE
        (\s+TABLE\s+OF\s+|\s+)?                   # optional TABLE OF
        (?P<dtype>\w+)                            # datatype name
    )""",
    re.IGNORECASE | re.VERBOSE
)

class Unit(BaseModel):
    pgm_name: str
    inc_name: str
    type: str
    name: Optional[str] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    code: Optional[str] = ""

def migrate_type_declaration(stmt: str, dtype: str) -> str:
    """If dtype is obsolete, replace with new and add TODO."""
    dtype_up = dtype.upper()
    if dtype_up in OBSOLETE_TYPE_MAP:
        new_dtype = OBSOLETE_TYPE_MAP[dtype_up]
        # Replace old with new type name
        new_stmt = re.sub(rf"\b{dtype}\b", new_dtype, stmt, flags=re.IGNORECASE)
        # TODO comment
        todo_comment = (
            f"* TODO: {dtype_up} is obsolete in S/4HANA (SAP Note 2220005), "
            f"replaced with {new_dtype}. Adjust code and dependent logic."
        )
        # ✅ Updated order: code first, then TODO comment
        return new_stmt + "\n" + todo_comment
    return stmt

def find_type_decls(code: str):
    out = []
    for m in TYPE_DECL_RE.finditer(code):
        out.append({
            "full": m.group("full"),
            "table": m.group("dtype"),  # keeping key name "table" for compatibility
            "span": m.span(0),
            "stmt_type": "DECLARATION"
        })
    return out

def apply_span_replacements(src: str, repls: List[Tuple[Tuple[int, int], str]]) -> str:
    out = src
    # Apply replacements from last to first (to not break indexes)
    for (s, e), r in sorted(repls, key=lambda x: x[0][0], reverse=True):
        out = out[:s] + r + out[e:]
    return out

@app.post("/remediate-array")
def remediate_array(units: List[Unit]):
    results = []
    for u in units:
        src = u.code or ""
        decls = find_type_decls(src)
        replacements = []
        selects_metadata = []  # keep same response style

        for decl in decls:
            dtype = decl["table"]
            sel_info = {
                "table": dtype,
                "target_type": None,
                "target_name": None,
                "start_char_in_unit": decl["span"][0],
                "end_char_in_unit": decl["span"][1],
                "used_fields": [],
                "ambiguous": False,
                "suggested_fields": None,
                "suggested_statement": None
            }
            new_stmt = migrate_type_declaration(decl["full"], dtype)
            if new_stmt != decl["full"]:
                replacements.append((decl["span"], new_stmt))
                sel_info["suggested_statement"] = new_stmt
            selects_metadata.append(sel_info)

        _ = apply_span_replacements(src, replacements)

        obj = json.loads(u.model_dump_json())
        obj["selects"] = selects_metadata
        results.append(obj)

    return results