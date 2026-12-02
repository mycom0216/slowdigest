"""SQL 정규화: 리터럴을 ? 로 바꿔 같은 모양의 쿼리를 하나의 지문으로 묶는다."""
from __future__ import annotations

import hashlib
import re

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"--[^\n]*")
_STRING = re.compile(r"'(?:[^']|'')*'")
_PLACEHOLDER = re.compile(r"\$\d+")
_NUMBER = re.compile(r"\b0x[0-9a-f]+\b|\b\d+(?:\.\d+)?\b")
_SPACES = re.compile(r"\s+")
_VALUES_ROWS = re.compile(r"(values\s*\((?:\?|\s|,)*\))(?:\s*,\s*\((?:\?|\s|,)*\))+")
_IN_LIST = re.compile(r"\b(in|values)\s*\(\s*\?(?:\s*,\s*\?)*\s*\)")


def normalize(sql: str) -> str:
    s = _BLOCK_COMMENT.sub(" ", sql)
    s = _STRING.sub("?", s)
    s = _LINE_COMMENT.sub(" ", s)
    s = s.lower()
    s = _PLACEHOLDER.sub("?", s)
    s = _NUMBER.sub("?", s)
    s = _SPACES.sub(" ", s).strip()
    s = _VALUES_ROWS.sub(r"\1", s)
    s = _IN_LIST.sub(r"\1 (?+)", s)
    return s


def fingerprint_id(normalized: str) -> str:
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:8]
