from whypoint.judge.verify import MIN_CONFIDENCE, is_candidate, normalize, quote_verified


def test_normalize_collapses_whitespace():
    assert normalize("  a \n\t b  ") == "a b"


def test_quote_verified_whitespace_collapsed():
    assert quote_verified("매출액이  감소\n했다", "...매출액이 감소 했다...")


def test_quote_not_in_body():
    assert not quote_verified("영업이익 증가", "매출액이 감소 했다")


def test_empty_quote_never_verifies():
    assert not quote_verified("", "본문")
    assert not quote_verified("   ", "본문 본문")


def test_no_case_folding():
    assert not quote_verified("revenue", "Revenue fell")


def test_is_candidate_rules():
    assert MIN_CONFIDENCE == 0.7
    assert is_candidate("weaken", 0.7, True)
    assert not is_candidate("weaken", 0.69, True)
    assert not is_candidate("weaken", 0.9, False)
    assert not is_candidate("support", 0.99, True)
