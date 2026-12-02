"""지문별 집계."""
from __future__ import annotations

from dataclasses import dataclass, field

from .fingerprint import fingerprint_id, normalize
from .parser import Entry, ParseResult

SORT_KEYS = ("total", "max", "count", "avg")
EXAMPLE_LIMIT = 500


@dataclass
class Group:
    id: str
    fingerprint: str
    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0
    max_rows_examined: int | None = None
    example: str = ""
    first_ts: str | None = None
    last_ts: str | None = None
    _slowest: float = field(default=-1.0, repr=False)

    @property
    def avg_ms(self) -> float:
        return self.total_ms / self.count if self.count else 0.0

    def add(self, e: Entry) -> None:
        self.count += 1
        self.total_ms += e.duration_ms
        if e.duration_ms > self.max_ms:
            self.max_ms = e.duration_ms
        if e.rows_examined is not None:
            self.max_rows_examined = max(self.max_rows_examined or 0, e.rows_examined)
        if e.duration_ms > self._slowest:
            self._slowest = e.duration_ms
            self.example = e.sql[:EXAMPLE_LIMIT]
        if e.ts:
            if self.first_ts is None or e.ts < self.first_ts:
                self.first_ts = e.ts
            if self.last_ts is None or e.ts > self.last_ts:
                self.last_ts = e.ts


@dataclass
class Summary:
    dialect: str
    entries: int
    skipped: int
    total_ms: float
    groups: list[Group]
    group_count: int


def summarize(result: ParseResult, top: int = 10, sort: str = "total") -> Summary:
    if sort not in SORT_KEYS:
        raise ValueError(f"알 수 없는 정렬 기준: {sort}")
    groups: dict[str, Group] = {}
    for e in result.entries:
        norm = normalize(e.sql)
        gid = fingerprint_id(norm)
        g = groups.get(gid)
        if g is None:
            g = groups[gid] = Group(gid, norm)
        g.add(e)
    key = {
        "total": lambda g: g.total_ms,
        "max": lambda g: g.max_ms,
        "count": lambda g: g.count,
        "avg": lambda g: g.avg_ms,
    }[sort]
    ordered = sorted(groups.values(), key=lambda g: (-key(g), -g.count, g.id))
    return Summary(
        dialect=result.dialect,
        entries=len(result.entries),
        skipped=result.skipped,
        total_ms=sum(e.duration_ms for e in result.entries),
        groups=ordered[: max(top, 0)],
        group_count=len(groups),
    )
