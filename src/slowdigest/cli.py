from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .aggregate import SORT_KEYS, summarize
from .parser import parse
from .report import to_json, to_markdown


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="slowdigest")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("summarize", help="슬로우쿼리 로그를 지문별로 집계")
    s.add_argument("file")
    s.add_argument("--top", type=int, default=10)
    s.add_argument("--format", choices=["md", "json"], default="md")
    s.add_argument("--sort", choices=SORT_KEYS, default="total")
    s.add_argument("--dialect", choices=["auto", "mysql", "pg"], default="auto")
    args = p.parse_args(argv)

    try:
        text = Path(args.file).read_text(encoding="utf-8", errors="replace")
        result = parse(text, args.dialect)
        summary = summarize(result, args.top, args.sort)
    except (OSError, ValueError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 2
    print(to_json(summary) if args.format == "json" else to_markdown(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
