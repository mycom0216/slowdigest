import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))

import make_samples  # noqa: E402
from slowdigest import cli  # noqa: E402
from slowdigest.aggregate import summarize  # noqa: E402
from slowdigest.fingerprint import normalize  # noqa: E402
from slowdigest.parser import detect_format, parse  # noqa: E402

MYSQL_BLOCK = """\
# Time: 2026-12-01T10:00:05.000000Z
# User@Host: app[app] @ [10.0.0.5]  Id: 12
# Query_time: 2.500000  Lock_time: 0.000100 Rows_sent: 1  Rows_examined: 123456
use shop;
SET timestamp=1764583205;
SELECT *
FROM orders WHERE id = 7;
# Time: 2026-12-01T10:00:09.000000Z
# User@Host: app[app] @ [10.0.0.5]  Id: 13
# Query_time: 0.100000  Lock_time: 0.000000 Rows_sent: 1  Rows_examined: 5
SELECT 1;
"""

PG_BLOCK = """\
2026-12-01 10:00:05.123 UTC [4242] LOG:  duration: 1234.567 ms  statement: SELECT a
\tFROM t
\tWHERE id IN (1, 2)
2026-12-01 10:00:06.000 UTC [1] LOG:  checkpoint starting: time
2026-12-01 10:00:07.000 UTC [4243] LOG:  duration: 10.000 ms  execute S_1: UPDATE t SET x = 1
"""


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TestParser(unittest.TestCase):
    def test_detect(self):
        self.assertEqual(detect_format(MYSQL_BLOCK), "mysql")
        self.assertEqual(detect_format(PG_BLOCK), "pg")
        with self.assertRaises(ValueError):
            detect_format("hello world")

    def test_mysql_multiline_and_fields(self):
        r = parse(MYSQL_BLOCK)
        self.assertEqual(len(r.entries), 2)
        e = r.entries[0]
        self.assertAlmostEqual(e.duration_ms, 2500.0)
        self.assertEqual(e.rows_examined, 123456)
        self.assertEqual(e.sql, "SELECT * FROM orders WHERE id = 7")
        self.assertEqual(e.ts, "2026-12-01T10:00:05.000000Z")

    def test_pg_multiline_and_noise(self):
        r = parse(PG_BLOCK)
        self.assertEqual(len(r.entries), 2)
        self.assertEqual(r.skipped, 1)
        self.assertEqual(r.entries[0].sql, "SELECT a FROM t WHERE id IN (1, 2)")
        self.assertAlmostEqual(r.entries[0].duration_ms, 1234.567)
        self.assertIsNone(r.entries[0].rows_examined)
        self.assertEqual(r.entries[1].sql, "UPDATE t SET x = 1")


class TestNormalize(unittest.TestCase):
    def test_numbers_and_strings(self):
        self.assertEqual(
            normalize("SELECT * FROM t1 WHERE id = 42 AND name = 'it''s'"),
            "select * from t1 where id = ? and name = ?",
        )

    def test_identifier_digits_untouched(self):
        self.assertIn("t1", normalize("select a2 from t1 where x = 3"))
        self.assertIn("a2", normalize("select a2 from t1 where x = 3"))

    def test_in_list_collapses(self):
        a = normalize("select 1 from t where id in (1, 2, 3)")
        b = normalize("select 1 from t where id in (4)")
        self.assertEqual(a, b)
        self.assertIn("in (?+)", a)

    def test_comments_and_case(self):
        a = normalize("/* app=web */ SELECT *   FROM   t -- trailing\nWHERE x = 1")
        b = normalize("select * from t where x = 2")
        self.assertEqual(a, b)

    def test_values_rows_collapse(self):
        a = normalize("INSERT INTO t (a,b) VALUES (1,'x'),(2,'y'),(3,'z')")
        b = normalize("INSERT INTO t (a,b) VALUES (9,'q')")
        self.assertEqual(a, b)

    def test_postgres_placeholders(self):
        self.assertEqual(normalize("select * from t where a = $1 and b = $2"),
                         "select * from t where a = ? and b = ?")


class TestAggregate(unittest.TestCase):
    def test_math(self):
        text = (
            "# Query_time: 1.000000  Lock_time: 0 Rows_sent: 1  Rows_examined: 10\n"
            "select * from t where id = 1;\n"
            "# Query_time: 3.000000  Lock_time: 0 Rows_sent: 1  Rows_examined: 99\n"
            "select * from t where id = 2;\n"
            "# Query_time: 0.500000  Lock_time: 0 Rows_sent: 1  Rows_examined: 5\n"
            "select 1;\n"
        )
        s = summarize(parse(text), top=5)
        self.assertEqual(s.group_count, 2)
        g = s.groups[0]
        self.assertEqual(g.count, 2)
        self.assertAlmostEqual(g.total_ms, 4000.0)
        self.assertAlmostEqual(g.avg_ms, 2000.0)
        self.assertAlmostEqual(g.max_ms, 3000.0)
        self.assertEqual(g.max_rows_examined, 99)
        self.assertEqual(g.example, "select * from t where id = 2")

    # 상위 N개 출력은 목록을 읽기 좋게 줄이는 기능이다. 전체 로그에서 계산한 건수는 그대로 유지해야 한다.
    def test_top_limits_groups_but_not_counts(self):
        r = parse(make_samples.make_mysql())
        s = summarize(r, top=2)
        self.assertEqual(len(s.groups), 2)
        self.assertEqual(s.group_count, 5)
        self.assertEqual(s.entries, 190)

    def test_invalid_sort(self):
        with self.assertRaises(ValueError):
            summarize(parse(MYSQL_BLOCK), sort="nope")


class TestSamples(unittest.TestCase):
    def test_committed_samples_match_generator(self):
        for name, fn in (("mysql_slow.log", make_samples.make_mysql), ("pg.log", make_samples.make_pg)):
            on_disk = (ROOT / "samples" / name).read_text(encoding="utf-8").replace("\r\n", "\n")
            self.assertEqual(on_disk, fn(), name)

    def test_mysql_sample_counts(self):
        r = parse((ROOT / "samples" / "mysql_slow.log").read_text(encoding="utf-8"))
        s = summarize(r, top=10, sort="count")
        self.assertEqual(r.entries and len(r.entries), 190)
        self.assertEqual(s.group_count, 5)
        self.assertEqual([g.count for g in s.groups], [90, 40, 30, 20, 10])
        self.assertEqual(r.skipped, 3)  # mysqld 헤더 3줄

    def test_pg_sample_counts(self):
        r = parse((ROOT / "samples" / "pg.log").read_text(encoding="utf-8"))
        s = summarize(r, top=10, sort="count")
        self.assertEqual(len(r.entries), 200)
        self.assertEqual(s.group_count, 4)
        self.assertEqual([g.count for g in s.groups], [70, 60, 50, 20])
        self.assertEqual(r.skipped, 15)

    def test_generator_deterministic(self):
        self.assertEqual(make_samples.make_mysql(), make_samples.make_mysql())
        self.assertEqual(make_samples.make_pg(), make_samples.make_pg())


class TestCli(unittest.TestCase):
    def test_json_output(self):
        code, out, _ = run_cli("summarize", str(ROOT / "samples" / "mysql_slow.log"),
                               "--top", "3", "--format", "json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["summary"]["entries"], 190)
        self.assertEqual(len(data["groups"]), 3)
        self.assertIn("max_rows_examined", data["groups"][0])

    def test_markdown_output(self):
        code, out, _ = run_cli("summarize", str(ROOT / "samples" / "pg.log"), "--top", "2")
        self.assertEqual(code, 0)
        self.assertIn("# SlowDigest 리포트", out)
        self.assertIn("```sql", out)

    def test_missing_file_exit_2(self):
        code, _, err = run_cli("summarize", str(ROOT / "nope.log"))
        self.assertEqual(code, 2)
        self.assertIn("오류", err)

    def test_unknown_format_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.log"
            p.write_text("nothing here\n", encoding="utf-8")
            code, _, err = run_cli("summarize", str(p))
        self.assertEqual(code, 2)
        self.assertIn("지원하지 않는", err)


if __name__ == "__main__":
    unittest.main()
