from fastapi import FastAPI
from pydantic import BaseModel
from typing import List, Optional, Tuple
import re
import json

app = FastAPI(title="ABAP Declaration Migration for SAP Note 2220005 (Pricing & Condition Technique)")

OBSOLETE_TYPE_MAP = {
    "KONV": "PRCD_ELEMENTS",
    "DZAEHK": "VFPRC_COND_COUNT",
    "DZAEKO": "VFPRC_COND_COUNT_HEAD"
}

TYPE_DECL_RE = re.compile(
    r"""\b(?P<full>
        (DATA|TYPES|FIELD\-SYMBOLS|CONSTANTS)
        [^.\n]*?
        \b(TYPE|LIKE)\b
        (\s+TABLE\s+OF\s+|\s+)? 
        (?P<dtype>\w+)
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

def migrate_type_declaration_todo(stmt: str, dtype: str) -> Optional[str]:
    """If dtype is obsolete, return TODO comment. Else return None."""
    dtype_up = dtype.upper()
    if dtype_up in OBSOLETE_TYPE_MAP:
        new_dtype = OBSOLETE_TYPE_MAP[dtype_up]
        todo_comment = (
            f"* TODO: {dtype_up} is obsolete in S/4HANA (SAP Note 2220005), "
            f"replaced with {new_dtype}. Adjust code and dependent logic."
        )
        return todo_comment
    return None  # Not obsolete => no select entry

def find_type_decls(code: str):
    out = []
    for m in TYPE_DECL_RE.finditer(code):
        out.append({
            "full": m.group("full"),
            "table": m.group("dtype"),
            "span": m.span(0),
            "stmt_type": "DECLARATION"
        })
    return out

@app.post("/remediate-array")
async def remediate_array(units: List[Unit]):
    results = []
    for u in units:
        src = u.code or ""
        decls = find_type_decls(src)
        selects_metadata = []

        for decl in decls:
            dtype = decl["table"]
            suggested_statement = migrate_type_declaration_todo(decl["full"], dtype)
            if suggested_statement:
                sel_info = {
                    "table": dtype,
                    "target_type": None,
                    "target_name": None,
                    "start_char_in_unit": decl["span"][0],
                    "end_char_in_unit": decl["span"][1],
                    "used_fields": [],
                    "ambiguous": False,
                    "suggested_fields": None,
                    "suggested_statement": suggested_statement
                }
                selects_metadata.append(sel_info)
            # If no suggestion, do NOT add to selects

        obj = json.loads(u.model_dump_json())
        obj["selects"] = selects_metadata  # selects is an empty array if nothing obsolete found
        results.append(obj)

    return results