"""Card notation: integers 0..51 inside, two-character strings like "Ah" outside."""

RANKS = "23456789TJQKA"
SUITS = "cdhs"


def parse_card(text: str) -> int:
    """Return the integer for a card such as "Ah", "td" or "10s"."""
    t = text.strip()
    if len(t) == 3 and t[:2] == "10":
        t = "T" + t[2]
    if len(t) != 2:
        raise ValueError(f"not a card: {text!r}")
    rank = RANKS.find(t[0].upper())
    suit = SUITS.find(t[1].lower())
    if rank < 0 or suit < 0:
        raise ValueError(f"not a card: {text!r}")
    return rank * 4 + suit


def card_str(card: int) -> str:
    return RANKS[card >> 2] + SUITS[card & 3]


def parse_cards(text: str) -> list[int]:
    """Parse cards written together ("AhKd") or apart ("Ah Kd")."""
    compact = text.replace(" ", "")
    if len(compact) % 2:
        raise ValueError(f"odd number of characters in cards: {text!r}")
    return [parse_card(compact[i : i + 2]) for i in range(0, len(compact), 2)]
