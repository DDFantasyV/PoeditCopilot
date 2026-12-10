# Format characters that are safe to remove from the translations produced
# by this project.  They are written as escapes so they stay visible in code
# review and cannot be lost by an editor.
INVISIBLE_CHARS = (
    "\u00ad"                          # SOFT HYPHEN
    "\u200b\u200c\u200d\u200e\u200f"  # ZWSP, ZWNJ, ZWJ, LRM, RLM
    "\u202a\u202b\u202c\u202d\u202e"  # bidi embedding / override
    "\u2060\u2061\u2062\u2063\u2064"  # word joiner, invisible operators
    "\u2066\u2067\u2068\u2069"        # bidi isolates
    "\ufeff"                          # BOM / zero-width no-break space
)

INVISIBLE_SET = frozenset(INVISIBLE_CHARS)
_DELETE_TABLE = {ord(char): None for char in INVISIBLE_CHARS}


def find_invisible(text):
    """Return ``[(index, char), ...]`` for every invisible character."""

    value = str(text or "")
    return [(index, char) for index, char in enumerate(value) if char in INVISIBLE_SET]


def has_invisible(text):
    """Return True when *text* contains at least one invisible character."""

    return any(char in INVISIBLE_SET for char in str(text or ""))


def clean_invisible(text):
    """Return ``(cleaned_text, removed)``."""

    value = str(text or "")
    removed = find_invisible(value)
    if not removed:
        return value, []
    return value.translate(_DELETE_TABLE), removed


def count_removed(removed):
    """Count removed characters by code point."""

    counts = {}
    for _index, char in removed:
        counts[char] = counts.get(char, 0) + 1
    return counts


def describe_counts(counts):
    """Format a ``{char: count}`` mapping for the log window."""

    parts = []
    for char, count in sorted(counts.items(), key=lambda item: ord(item[0])):
        parts.append(f"U+{ord(char):04X} x{count}")
    return ", ".join(parts)
