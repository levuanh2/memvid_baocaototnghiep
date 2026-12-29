"""Check simple Vietnamese derivative statements independently of provenance."""
import re

_TERM = r"[^\s.,;:!?]+"
_DIRECT = re.compile(rf"đạo hàm (?:của )?({_TERM}) (?:là|=) ({_TERM})")
_REVERSE = re.compile(rf"(?:đa thức |hàm số )?({_TERM}) có đạo hàm (?:là )?({_TERM})")


def applies(question: str) -> bool:
    return bool(re.search(r"đạo hàm (?:của )?[^ ]*[0-9²³^()+*/-]|đạo hàm (?:của )?[a-z]\b",
                          " ".join(question.casefold().split())))


def supported(answer: str, chunks: list) -> bool:
    """Require the same ordered pair in an affirmative sentence, no extra claims."""
    def relations(text):
        for sentence in re.split(r"[.!?;\n]+", text.casefold()):
            s = " ".join(sentence.split()).removeprefix("theo tài liệu, ")
            if s:
                match = _DIRECT.fullmatch(s) or _REVERSE.fullmatch(s)
                yield match.groups() if match else None

    facts = {pair for chunk in chunks for pair in relations(str(chunk)) if pair}
    claims = list(relations(answer))
    return bool(claims) and all(pair in facts for pair in claims)
