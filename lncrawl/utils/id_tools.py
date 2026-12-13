"""Short record ids.

Six symbols of Crockford base32 — ``0-9`` plus ``A-Z`` without ``I``, ``L``,
``O`` and ``U``. Thirty-two symbols is exactly five bits, so six characters
cover ``2 ** 30 = 1_073_741_824`` values and the sampler needs no modulo bias.

The alphabet is the point: ``I`` and ``L`` read as ``1``, ``O`` as ``0``, and
``U`` is dropped so that a random string cannot spell a slur. A lowercase id
typed by hand is folded back to the canonical uppercase form.

An id is a label, not a secret. Six characters are short enough to enumerate,
so everything private stays behind the API's authentication; never treat an id
as a capability.
"""

import os

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LENGTH = 6
SPACE = len(ALPHABET) ** LENGTH

_INDEX = {char: value for value, char in enumerate(ALPHABET)}
_CONFUSABLE = {"I": "1", "L": "1", "O": "0"}


def normalize(value: str) -> str:
    """Uppercase an id and fold the characters Crockford treats as equivalent."""
    text = (value or "").strip().upper()
    return "".join(_CONFUSABLE.get(char, char) for char in text)


def is_id(value: str) -> bool:
    """True when ``value`` is a well-formed id after normalisation.

    All-digit and all-same-character strings are rejected so that a generated
    id can never be mistaken for a serial number, and the 32 trivially
    guessable ones never exist.
    """
    code = normalize(value)
    if len(code) != LENGTH:
        return False
    if any(char not in _INDEX for char in code):
        return False
    if code.isdigit():
        return False
    return len(set(code)) > 1


def generate_id() -> str:
    """A uniform random id.

    Thirty bits read from ``os.urandom``: ``2 ** 32`` is an exact multiple of
    the ``2 ** 30`` space, so the shift keeps the distribution flat. Collisions
    are not impossible, only unlikely — at ``n`` rows a new id collides with
    probability ``n / SPACE`` (about 1 in 1,000 at a million rows). ``dao/_base``
    re-keys a collision before its INSERT; the primary key remains the backstop
    for the cross-process race, which is the ceiling this length buys.
    """
    while True:
        value = int.from_bytes(os.urandom(4), "big") >> 2
        chars = []
        for _ in range(LENGTH):
            value, rest = divmod(value, len(ALPHABET))
            chars.append(ALPHABET[rest])
        code = "".join(reversed(chars))
        if is_id(code):
            return code
