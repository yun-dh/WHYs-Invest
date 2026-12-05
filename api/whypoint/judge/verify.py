"""Pure helpers: verify an LLM-cited quote against the disclosure body, and the candidate rule."""

MIN_CONFIDENCE = 0.7


def normalize(text: str) -> str:
    return " ".join(text.split())


def quote_verified(quote: str, body: str) -> bool:
    q = normalize(quote)
    if not q:
        return False
    return q in normalize(body)


def is_candidate(label: str, confidence: float, verified: bool) -> bool:
    return label == "weaken" and verified and confidence >= MIN_CONFIDENCE
