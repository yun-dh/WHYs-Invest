"""Titles below are made-up, not yet checked against real DART report_nm values."""

import pytest

from whypoint.disclosures.rules import important_label


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("유상증자결정", "유상증자"),
        ("유무상증자결정", "유상증자"),
        ("감자결정", "감자"),
        ("최대주주변경", "최대주주 변경"),
        ("매매거래정지", "거래정지"),
        ("상장폐지결정", "상장폐지"),
        ("단일판매ㆍ공급계약체결", "공급계약"),
        ("단일판매·공급계약체결", "공급계약"),
        ("단일판매 · 공급계약 체결", "공급계약"),
        ("단일판매ㆍ공급계약해지", "공급계약"),
        ("[기재정정]유상증자결정", "유상증자"),
        ("[첨부정정] 최대주주 변경", "최대주주 변경"),
        ("[연장결정][기재정정]감자결정", "감자"),
        ("[기재정정] [연장결정] 감자결정", "감자"),
        ("유 상 증 자 결 정", "유상증자"),
        ("유상감자결정", "감자"),
        ("무상감자결정", "감자"),
    ],
)
def test_important_titles_get_a_label(title, label):
    assert important_label(title) == label


@pytest.mark.parametrize(
    "title",
    [
        "유상증자결정(자회사의 주요경영사항)",
        "유상증자결정(종속회사의 주요경영사항)",
        "[상장폐지관련]주주총회소집공고",
        "[기재정정]단일판매ㆍ공급계약체결(자회사의 주요경영사항)",
        "분기보고서(2026.09)",
        "주주총회소집공고",
        "감사보고서 제출",
        "무상증자결정",
        "유상증자 효력발생",
        "",
        "   ",
    ],
)
def test_other_titles_get_no_label(title):
    assert important_label(title) is None


def test_bracket_is_only_stripped_at_the_start():
    assert important_label("감자결정[정정]") == "감자"
