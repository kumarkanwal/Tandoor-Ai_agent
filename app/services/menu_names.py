"""Parse quantities and ordering phrases without changing dish names."""

import re

NUMBERS = {
    "ek": 1,
    "aik": 1,
    "one": 1,
    "do": 2,
    "two": 2,
    "teen": 3,
    "three": 3,
    "char": 4,
    "chaar": 4,
    "four": 4,
    "paanch": 5,
    "panch": 5,
    "five": 5,
}
ADD_END = r"add(?:\s+(?:kar\s+(?:do|den|dein)|karo|karein))?"
ENDING = rf"(?:{ADD_END}|chahiye|chahiya|chahye|dena|de\s+do)"


def quantity_word(word: str) -> int | None:
    word = word.casefold()
    return int(word) if word.isdecimal() else NUMBERS.get(word)


def clean_selection(text: str) -> tuple[str, int | None]:
    """Remove ordering wrappers and return any explicit quantity."""
    name = text.strip().strip(".!?, ")
    name = re.sub(r"^(?:please\s+)?add\s+", "", name, flags=re.IGNORECASE)
    name = re.sub(
        rf"\s+(?:bhi\s+)?{ENDING}(?:\s+please)?$",
        "",
        name,
        flags=re.IGNORECASE,
    ).strip()
    parts = name.split()
    quantity = None
    if len(parts) > 1 and (quantity := quantity_word(parts[0])) is not None:
        parts = parts[1:]
    elif (
        len(parts) > 2
        and (last := quantity_word(parts[-1])) is not None
        and 1 <= last <= 20
    ):
        quantity = last
        parts = parts[:-1]
    return " ".join(parts), quantity


def parse_addition(text: str) -> tuple[str, int] | None:
    """Recognize an explicit new selection in English or Roman Urdu."""
    text = text.strip().strip(".!?, ")
    if re.match(r"^(?:nahi|nahin|no|sirf|bas|only|just|aur)\b", text, re.IGNORECASE):
        return None
    starts_add = re.match(r"^(?:please\s+)?add\s+", text, re.IGNORECASE)
    ends_add = re.search(
        rf"\s+(?:bhi\s+)?{ADD_END}(?:\s+please)?$", text, re.IGNORECASE
    )
    ends_request = re.search(
        r"\s+(?:chahiye|chahiya|chahye|dena|de\s+do)$", text, re.IGNORECASE
    )
    first = text.split(maxsplit=1)[0] if text else ""
    if not (
        starts_add or ends_add or (ends_request and quantity_word(first) is not None)
    ):
        return None
    name, quantity = clean_selection(text)
    return (name, quantity if quantity is not None else 1) if name else None
