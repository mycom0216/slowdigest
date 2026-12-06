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
        # 그룹의 대표 예시는 처음 본 쿼리가 아니라 가장 느린 실행에서 고른다. 원문 일부가 남기 때문에 보고서의 공유 범위에 주의한다.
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


# 평균 지연이 가장 큰 쿼리와 전체 시간을 가장 많이 쓰는 쿼리는 같지 않을 수 있습니다.
# 느린 요청 한 건에 집중할 때와 반복 호출의 총비용을 줄일 때 어떤 순위 기준을 써야 하는지 구분하세요.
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
    # 화면에 노출할 그룹만 top으로 자른다. 전체 실행 횟수, 누적 시간과 실제 그룹 수는 순위 제한의 영향을 받지 않는다.
    return Summary(
        dialect=result.dialect,
        entries=len(result.entries),
        skipped=result.skipped,
        total_ms=sum(e.duration_ms for e in result.entries),
        groups=ordered[: max(top, 0)],
        group_count=len(groups),
    )
