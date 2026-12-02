"""고정 시드로 합성 슬로우쿼리 로그를 생성한다 (실제 서비스 데이터 아님).

    python samples/make_samples.py

mysql_slow.log: 190건 / 지문 5개, pg.log: 200건 / 지문 4개 (+ 체크포인트 노이즈 15줄)
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 20261202
BASE = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
STATUSES = ["PAID", "PENDING", "SHIPPED", "CANCELLED"]
WORDS = ["kim", "lee", "park", "choi", "jung", "kang"]
ACTIONS = ["login", "logout", "update_profile", "reset_password"]


def _ints(rng: random.Random, lo: int, hi: int, n_lo: int, n_hi: int) -> str:
    return ", ".join(str(rng.randint(lo, hi)) for _ in range(rng.randint(n_lo, n_hi)))


def mysql_templates(rng: random.Random):
    def orders(i: int) -> str:
        prefix = "/* app=web */ " if i < 10 else ""
        return (f"{prefix}SELECT * FROM orders WHERE customer_id = {rng.randint(1, 50000)} "
                f"AND status = '{rng.choice(STATUSES)}'")

    def events(i: int) -> str:
        return f"SELECT COUNT(*) FROM events WHERE created_at >= '2026-11-{rng.randint(1, 28):02d}'"

    def inventory(i: int) -> str:
        return (f"UPDATE inventory SET stock = stock - {rng.randint(1, 5)} "
                f"WHERE sku IN ({_ints(rng, 1000, 9999, 2, 6)})")

    def users(i: int) -> str:
        return ("SELECT u.name, o.total FROM users u JOIN orders o ON o.user_id = u.id "
                f"WHERE u.email LIKE '%{rng.choice(WORDS)}%'")

    def audit(i: int) -> str:
        payload = "it''s ok" if i % 3 == 0 else "done"
        return (f"INSERT INTO audit_log (user_id, action, payload) VALUES "
                f"({rng.randint(1, 5000)}, '{rng.choice(ACTIONS)}', '{payload}')")

    # (생성 함수, 건수, 시간 범위(초), rows_examined 범위)
    return [
        (orders, 90, (1.2, 4.5), (50_000, 400_000)),
        (events, 40, (3.0, 9.0), (1_000_000, 3_000_000)),
        (inventory, 30, (0.8, 2.0), (1_000, 20_000)),
        (users, 20, (5.0, 12.0), (500_000, 900_000)),
        (audit, 10, (1.0, 1.5), (0, 0)),
    ]


def pg_templates(rng: random.Random):
    def orders(i: int) -> str:
        return f"SELECT * FROM orders WHERE customer_id = {rng.randint(1, 50000)} ORDER BY created_at DESC"

    def items(i: int) -> str:
        return ("SELECT product_id, SUM(qty)\n\tFROM order_items\n\tWHERE order_id IN "
                f"({_ints(rng, 1, 90000, 2, 7)})\n\tGROUP BY product_id")

    def sessions(i: int) -> str:
        return f"UPDATE sessions SET last_seen = now() WHERE token = '{rng.getrandbits(48):012x}'"

    def logs(i: int) -> str:
        return f"SELECT * FROM logs WHERE message ILIKE '%{rng.choice(WORDS)}%'"

    return [
        (orders, 70, (800, 3000)),
        (items, 50, (500, 2500)),
        (sessions, 60, (300, 900)),
        (logs, 20, (2000, 8000)),
    ]


def make_mysql(seed: int = SEED) -> str:
    rng = random.Random(seed)
    jobs = []
    for fn, count, (d_lo, d_hi), (r_lo, r_hi) in mysql_templates(rng):
        for i in range(count):
            jobs.append((fn(i), rng.uniform(d_lo, d_hi), rng.randint(r_lo, r_hi)))
    rng.shuffle(jobs)
    lines = [
        "/usr/sbin/mysqld, Version: 8.0.35 (synthetic). started with:",
        "Tcp port: 3306  Unix socket: /var/run/mysqld/mysqld.sock",
        "Time                 Id Command    Argument",
    ]
    t = BASE
    for n, (sql, dur, rows) in enumerate(jobs):
        t += timedelta(seconds=rng.randint(1, 20))
        lines += [
            f"# Time: {t.strftime('%Y-%m-%dT%H:%M:%S')}.000000Z",
            f"# User@Host: app[app] @ [10.0.0.{rng.randint(2, 9)}]  Id: {100 + n}",
            f"# Query_time: {dur:.6f}  Lock_time: 0.000100 Rows_sent: 1  Rows_examined: {rows}",
            f"SET timestamp={int(t.timestamp())};",
            sql + ";",
        ]
    return "\n".join(lines) + "\n"


def make_pg(seed: int = SEED) -> str:
    rng = random.Random(seed + 1)
    jobs = []
    for fn, count, (d_lo, d_hi) in pg_templates(rng):
        for i in range(count):
            sql = fn(i)
            kind = "statement"
            if fn.__name__ == "sessions" and i < 10:
                kind = "execute S_1"
            jobs.append((sql, rng.uniform(d_lo, d_hi), kind))
    rng.shuffle(jobs)
    noise_at = set(rng.sample(range(len(jobs)), 15))
    lines = []
    t = BASE
    for n, (sql, dur, kind) in enumerate(jobs):
        t += timedelta(seconds=rng.randint(1, 20))
        stamp = t.strftime("%Y-%m-%d %H:%M:%S") + f".{rng.randint(0, 999):03d} UTC"
        lines.append(f"{stamp} [{4000 + n}] LOG:  duration: {dur:.3f} ms  {kind}: {sql}")
        if n in noise_at:
            lines.append(f"{stamp} [1] LOG:  checkpoint starting: time")
    return "\n".join(lines) + "\n"


def main() -> None:
    here = Path(__file__).resolve().parent
    (here / "mysql_slow.log").write_text(make_mysql(), encoding="utf-8", newline="\n")
    (here / "pg.log").write_text(make_pg(), encoding="utf-8", newline="\n")
    print("생성 완료: mysql_slow.log, pg.log")


if __name__ == "__main__":
    main()
