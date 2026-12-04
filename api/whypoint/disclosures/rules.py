"""Pure rule: is a DART disclosure title an important one? No database, no I/O.

Keyword strings are not yet checked against real DART `report_nm` values.
감사의견 is deliberately not produced: a title alone cannot tell an unqualified opinion from a
qualified one, so it stays out of scope until checked against real DART data.
"""

import re

# Titles about a subsidiary's own matter are not this company's disclosure.
_SUBSIDIARY = ("자회사의주요경영사항", "종속회사의주요경영사항")

# (normalized keyword, label), checked in order, first match wins. No keyword is a substring of
# another, and "유상증자결정" cannot match inside "감자결정", "무상증자결정" or "유무상증자결정".
_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("유상증자결정", "유상증자"),
    ("유무상증자결정", "유상증자"),
    ("감자결정", "감자"),
    ("최대주주변경", "최대주주 변경"),
    ("매매거래정지", "거래정지"),
    ("상장폐지", "상장폐지"),
    ("단일판매·공급계약체결", "공급계약"),
    ("단일판매·공급계약해지", "공급계약"),
)

_BRACKET_PREFIX = re.compile(r"^(?:\[[^\]]*\])+")


def _normalize(report_nm: str) -> str:
    """Drop bracket prefixes like [기재정정], all whitespace, and unify ㆍ to ·."""
    text = "".join(report_nm.split()).replace("ㆍ", "·")
    return _BRACKET_PREFIX.sub("", text)


def important_label(report_nm: str) -> str | None:
    """Short user-facing type name for an important disclosure title, else None."""
    text = _normalize(report_nm)
    if any(marker in text for marker in _SUBSIDIARY):
        return None
    for keyword, label in _KEYWORDS:
        if keyword in text:
            return label
    return None
