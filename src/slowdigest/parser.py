"""MySQL slow log / PostgreSQL log_min_duration_statement 로그 파서."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Entry:
    ts: str | None
    duration_ms: float
    rows_examined: int | None
    sql: str
    dialect: str


@dataclass
class ParseResult:
    entries: list[Entry]
    skipped: int
    dialect: str


_MY_QT = re.compile(
    r"^#\s*Query_time:\s*([\d.]+)"
    r"(?:.*?Rows_examined:\s*(\d+))?"
)
_MY_TIME = re.compile(r"^#\s*Time:\s*(\S+)")
_PG_START = re.compile(r"^(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?)\b")
_PG_DUR = re.compile(
    r"^(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?).*?\bduration:\s*([\d.]+)\s*ms"
    r"\s+(?:statement|execute\s+[^:]*|bind\s+[^:]*|parse\s+[^:]*):\s*(.*)$"
)


def detect_format(text: str) -> str:
    if re.search(r"^#\s*Query_time:", text, re.M):
        return "mysql"
    if re.search(r"\bduration:\s*[\d.]+\s*ms", text):
        return "pg"
    raise ValueError("지원하지 않는 로그 형식입니다 (MySQL slow log 또는 PostgreSQL duration 로그만 지원)")


def _finish_sql(lines: list[str]) -> str:
    sql = " ".join(s.strip() for s in lines).strip()
    return sql[:-1].rstrip() if sql.endswith(";") else sql


# Query_time이 새 레코드의 경계다. MySQL의 초 단위 시간은 이 단계에서 밀리초로 바꿔 PostgreSQL 파서의 결과 단위와 통일한다.
def parse_mysql(text: str) -> ParseResult:
    entries: list[Entry] = []
    skipped = 0
    last_ts: str | None = None
    cur: dict | None = None

    def flush() -> None:
        nonlocal cur, skipped
        if cur is None:
            return
        sql = _finish_sql(cur["sql"])
        if sql:
            entries.append(Entry(cur["ts"], cur["dur"], cur["rows"], sql, "mysql"))
        else:
            skipped += 1
        cur = None

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = _MY_TIME.match(line)
        if m:
            flush()
            last_ts = m.group(1)
            continue
        if line.startswith("# User@Host"):
            flush()
            continue
        m = _MY_QT.match(line)
        if m:
            flush()
            rows = int(m.group(2)) if m.group(2) else None
            cur = {"ts": last_ts, "dur": float(m.group(1)) * 1000.0, "rows": rows, "sql": []}
            continue
        if cur is None:
            skipped += 1
            continue
        if line.startswith("#"):
            continue
        if not cur["sql"] and (line.startswith("SET timestamp") or line.lower().startswith("use ")):
            continue
        cur["sql"].append(line)
    flush()
    return ParseResult(entries, skipped, "mysql")


def parse_pg(text: str) -> ParseResult:
    entries: list[Entry] = []
    skipped = 0
    cur: dict | None = None

    def flush() -> None:
        nonlocal cur
        if cur is None:
            return
        sql = _finish_sql(cur["sql"])
        if sql:
            entries.append(Entry(cur["ts"], cur["dur"], None, sql, "pg"))
        cur = None

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = _PG_DUR.match(line)
        if m:
            flush()
            cur = {"ts": m.group(1), "dur": float(m.group(2)), "sql": [m.group(3)]}
            continue
        # 시간 접두어를 가진 일반 로그는 SQL 연속 줄이 아니다. 이전 문장을 확정하고 별도 레코드로 건너뛴다.
        if _PG_START.match(line):
            flush()
            skipped += 1
            continue
        if cur is not None and raw[:1] in (" ", "\t"):
            cur["sql"].append(line)
        else:
            flush()
            skipped += 1
    flush()
    return ParseResult(entries, skipped, "pg")


def parse(text: str, dialect: str = "auto") -> ParseResult:
    if dialect == "auto":
        dialect = detect_format(text)
    if dialect == "mysql":
        return parse_mysql(text)
    if dialect == "pg":
        return parse_pg(text)
    raise ValueError(f"알 수 없는 dialect: {dialect}")
