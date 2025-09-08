from fastapi import FastAPI
from pydantic import BaseModel
from typing import List, Optional
import re
import json

app = FastAPI(title="ABAP Declaration/Usage Migration for SAP Note 2220005 (Pricing & Condition Technique)")

OBSOLETE_TYPE_MAP = {
    "KONV": "PRCD_ELEMENTS",
    "DZAEHK": "VFPRC_COND_COUNT",
    "DZAEKO": "VFPRC_COND_COUNT_HEAD"
}

# Detect type/data element declarations (unchanged)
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

# ABAP SELECT regex for KONV (with/without JOIN, multiline etc.)
SELECT_KONV_RE = re.compile(
    r"""
        \bSELECT\b[\s\S]{1,1200}?          # "SELECT" ... (look ahead up to 1200 chars)
        \bFROM\b[\s\n]+                    # "FROM" (required, allow whitespace/newline)
        (?P<table>KONV)\b                  # "KONV", as a word
        (?:[^\w]|$)                        # not part of longer name like KONV2
    """,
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
    dtype_up = dtype.upper()
    if dtype_up in OBSOLETE_TYPE_MAP:
        new_dtype = OBSOLETE_TYPE_MAP[dtype_up]
        return (
            f"* TODO: {dtype_up} is obsolete in S/4HANA (SAP Note 2220005), "
            f"replaced with {new_dtype}. Adjust code and dependent logic."
        )
    return None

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

def find_select_konv(code: str):
    out = []
    for m in SELECT_KONV_RE.finditer(code):
        out.append({
            "full": m.group(0),
            "table": m.group("table"),
            "span": m.span(0),
            "stmt_type": "SELECT"
        })
    return out

@app.post("/remediate-array")
async def remediate_array(units: List[Unit]):
    results = []
    for u in units:
        src = u.code or ""
        selects_metadata = []

        # Type Declarations
        decls = find_type_decls(src)
        for decl in decls:
            dtype = decl["table"]
            suggested_statement = migrate_type_declaration_todo(decl["full"], dtype)
            if suggested_statement:
                selects_metadata.append({
                    "table": dtype,
                    "target_type": None,
                    "target_name": None,
                    "start_char_in_unit": decl["span"][0],
                    "end_char_in_unit": decl["span"][1],
                    "used_fields": [],
                    "ambiguous": False,
                    "suggested_fields": None,
                    "suggested_statement": suggested_statement
                })

        # KONV in SELECT ... FROM
        for sel in find_select_konv(src):
            dtype = sel["table"]  # this will always be KONV
            suggested_statement = (
                f"* TODO: SELECT from {dtype.upper()} is obsolete in S/4HANA "
                f"(SAP Note 2220005), replaced with {OBSOLETE_TYPE_MAP[dtype.upper()]}. "
                "Adjust code and dependent logic."
            )
            selects_metadata.append({
                "table": dtype,
                "target_type": None,
                "target_name": None,
                "start_char_in_unit": sel["span"][0],
                "end_char_in_unit": sel["span"][1],
                "used_fields": [],
                "ambiguous": False,
                "suggested_fields": None,
                "suggested_statement": suggested_statement
            })

        obj = json.loads(u.model_dump_json())
        obj["selects"] = selects_metadata
        results.append(obj)

    return results