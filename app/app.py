from fastapi import FastAPI
from pydantic import BaseModel
from typing import List, Dict, Optional, Any
import re
import json

app = FastAPI(
    title="Obsolete KONV/Condition technique usage scanner (SAP Note 2220005)",
    version="1.0"
)

OBSOLETE_TABLE_MAP = {
    "KONV": "PRCD_ELEMENTS",
}
OBSOLETE_TYPE_MAP = {
    "KONV": "PRCD_ELEMENTS",
    "DZAEHK": "VFPRC_COND_COUNT",
    "DZAEKO": "VFPRC_COND_COUNT_HEAD"
}

class Finding(BaseModel):
    pgm_name: Optional[str] = None
    inc_name: Optional[str] = None
    type: Optional[str] = None
    name: Optional[str] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    issue_type: Optional[str] = None
    severity: Optional[str] = None
    line: Optional[int] = None
    message: Optional[str] = None
    suggestion: Optional[str] = None
    snippet: Optional[str] = None
    meta: Optional[Dict[str, Any]] = None

class Unit(BaseModel):
    pgm_name: str
    inc_name: str
    type: str
    name: Optional[str] = ""
    start_line: Optional[int] = 0
    end_line: Optional[int] = 0
    code: Optional[str] = ""
    findings: Optional[List[Finding]] = None

# === ABAP SQL regex (KONV in any DML!) ===
SQL_KONV_RE = re.compile(
    r'''(?imx)
        (SELECT[\s\S]+?FROM|INSERT\s+INTO|UPDATE|DELETE\s+FROM)   # DML start
        [\s\S]{0,1000}?                                          # lookahead up to 1000 chars
        \b(?P<table>KONV)\b                                      # 'KONV' as a word
        (?!\w)                                                   # not part of eg 'KONVA'
    '''
)

# === ABAP declaration regex (KONV, DZAEHK, DZAEKO) ===
DECL_KONV_RE = re.compile(
    r'''(?imx)
        \b(?P<full>
            (DATA|TYPES|FIELD-SYMBOLS|CONSTANTS)
            [^.\n]*?
            \b(?:TYPE|LIKE)\b\s*(?:TABLE\s+OF\s+|\s+)? 
            (?P<dtype>KONV|DZAEHK|DZAEKO)\b
        )
    '''
)

def line_of_offset(text: str, off: int) -> int:
    return text.count('\n', 0, off) + 1
def snippet_at(text: str, start: int, end: int) -> str:
    s = max(0, start - 60)
    e = min(len(text), end + 60)
    return text[s:e].replace("\n", "\\n")

def analyze_unit(unit: Unit) -> Dict[str, Any]:
    src = unit.code or ""
    findings: List[Dict[str, Any]] = []
    # --- DML Statements
    for m in SQL_KONV_RE.finditer(src):
        table = m.group("table").upper()
        replacement = OBSOLETE_TABLE_MAP[table]
        sql_stmt = m.group(0)
        start_off, end_off = m.span()
        findings.append({
            "pgm_name": unit.pgm_name,
            "inc_name": unit.inc_name,
            "type": unit.type,
            "name": unit.name,
            "start_line": unit.start_line,
            "end_line": unit.end_line,
            "issue_type": "ObsoleteTableUsage",
            "severity": "error",
            "line": line_of_offset(src, start_off),
            "message": f"{table} table is obsolete in S/4HANA (SAP Note 2220005), replaced by {replacement}.",
            "suggestion": f"Rewrite statement using {replacement}. Adjust related logic.",
            "snippet": snippet_at(src, start_off, end_off),
            "meta": {
                "orig_sql": sql_stmt
            }
        })
    # --- Obsolete Declarations
    for m in DECL_KONV_RE.finditer(src):
        dtype = m.group("dtype").upper()
        replacement = OBSOLETE_TYPE_MAP[dtype]
        start_off, end_off = m.span()
        findings.append({
            "pgm_name": unit.pgm_name,
            "inc_name": unit.inc_name,
            "type": unit.type,
            "name": unit.name,
            "start_line": unit.start_line,
            "end_line": unit.end_line,
            "issue_type": "ObsoleteTypeDeclaration",
            "severity": "error",
            "line": line_of_offset(src, start_off),
            "message": f"{dtype} type is obsolete (SAP Note 2220005), replaced with {replacement}.",
            "suggestion": f"Change declaration to {replacement}.",
            "snippet": snippet_at(src, start_off, end_off),
            "meta": {
                "orig_decl": m.group(0)
            }
        })
    # --- Output structure
    res = unit.model_dump()
    res["findings"] = findings
    return res

@app.post("/remediate-array")
async def scan_kondition_obsolete(units: List[Unit]):
    return [analyze_unit(u) for u in units]

@app.get("/health")
def health():
    return {"ok": True}