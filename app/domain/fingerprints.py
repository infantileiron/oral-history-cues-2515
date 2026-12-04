import re
import unicodedata


def shingles(value):
    if not isinstance(value, str) or len(value) > 8000:
        return set()
    normalized = unicodedata.normalize("NFKC", value).casefold()
    words = re.findall(r"[a-z0-9]+|[\u3400-\u9fff]", normalized)
    return set(zip(words, words[1:])) if len(words) >= 5 else set()


def similar(left, right):
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def is_visible(row, levels):
    start, end = row.get("start_ms"), row.get("end_ms")
    return (row.get("license") in levels and type(start) is int and type(end) is int and 0 <= start < end
            and type(row.get("version")) is int and row["version"] >= 1 and bool(shingles(row.get("text"))))


def pair_signature(left, right):
    return sorted([[left["id"], left["version"]], [right["id"], right["version"]]])
