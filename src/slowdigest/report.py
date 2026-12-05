"""마크다운/JSON 리포트."""
from __future__ import annotations

import json

from .aggregate import Group, Summary


def _group_dict(g: Group) -> dict:
    return {
        "id": g.id,
        "fingerprint": g.fingerprint,
        "count": g.count,
        "total_ms": round(g.total_ms, 3),
        "avg_ms": round(g.avg_ms, 3),
        "max_ms": round(g.max_ms, 3),
        "max_rows_examined": g.max_rows_examined,
        "first_ts": g.first_ts,
        "last_ts": g.last_ts,
        "example": g.example,
    }


def to_json(s: Summary) -> str:
    data = {
        "summary": {
            "dialect": s.dialect,
            "entries": s.entries,
            "skipped_lines": s.skipped,
            "distinct_fingerprints": s.group_count,
            "total_ms": round(s.total_ms, 3),
        },
        "groups": [_group_dict(g) for g in s.groups],
    }
    return json.dumps(data, ensure_ascii=False, indent=2)


# 정규화 SQL에도 파이프가 들어올 수 있다. 표 전용 이스케이프를 적용해 Markdown 행이 뜻하지 않은 열로 갈라지지 않게 한다.
def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def to_markdown(s: Summary) -> str:
    out = [
        "# SlowDigest 리포트",
        "",
        f"- 형식: `{s.dialect}`",
        f"- 파싱된 쿼리: {s.entries}건 (건너뛴 줄 {s.skipped})",
        f"- 고유 지문: {s.group_count}개, 전체 소요 시간: {s.total_ms / 1000:.2f}s",
        "",
        "| # | ID | 건수 | 총(ms) | 평균(ms) | 최대(ms) | 최대 rows_examined | 지문 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i, g in enumerate(s.groups, 1):
        rows = "-" if g.max_rows_examined is None else str(g.max_rows_examined)
        out.append(
            f"| {i} | `{g.id}` | {g.count} | {g.total_ms:.1f} | {g.avg_ms:.1f} | "
            f"{g.max_ms:.1f} | {rows} | `{_cell(g.fingerprint)}` |"
        )
    out += ["", "## 대표 예시 (가장 느린 실행)", ""]
    for i, g in enumerate(s.groups, 1):
        out += [f"### {i}. `{g.id}`", "", "```sql", g.example, "```", ""]
    return "\n".join(out)
