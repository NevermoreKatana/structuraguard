"""Bounded evidence from bilingual column labels, independent of their positions."""

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence


def bounded_edit_distance(left: str, right: str, limit: int) -> int:
    """Вставки, удаления, замены и соседние перестановки: O(length × limit)."""
    overflow = limit + 1
    if abs(len(left) - len(right)) > limit:
        return overflow
    previous = {j: j for j in range(min(len(right), limit) + 1)}
    before_previous: dict[int, int] = {}
    for i, char in enumerate(left, 1):
        current = {0: i} if i <= limit else {}
        for j in range(max(1, i - limit), min(len(right), i + limit) + 1):
            value = min(
                previous.get(j, overflow) + 1,
                current.get(j - 1, overflow) + 1,
                previous.get(j - 1, overflow) + (char != right[j - 1]),
            )
            if i > 1 and j > 1 and char == right[j - 2] and left[i - 2] == right[j - 1]:
                value = min(value, before_previous.get(j - 2, overflow) + 1)
            current[j] = min(value, overflow)
        if min(current.values(), default=overflow) > limit:
            return overflow
        before_previous, previous = previous, current
    return previous.get(len(right), overflow)


_PERSON = {
    "given": ("firstname", "givenname", "имя"),
    "family": ("lastname", "familyname", "surname", "фамилия"),
}
_ALIASES = {
    "name": "given",
    "secondname": "family",
    "context": "context",
    "ctx": "context",
}
_COMPOSITE = {
    "имяфамилия": ("given", "family"),
    "фамилияимя": ("family", "given"),
    "firstnamelastname": ("given", "family"),
    "lastnamefirstname": ("family", "given"),
}
_HEADER_WORDS = frozenset(
    [
        "id",
        "name",
        "email",
        "phone",
        "address",
        "adr",
        "date",
        "time",
        "amount",
        "price",
        "quantity",
        "description",
        "status",
        "code",
        "city",
        "country",
        "latitude",
        "longitude",
        "magnitude",
        "mag",
        "depth",
        "place",
        "message",
        "value",
        "timestamp",
    ]
)


def _words(label: str) -> list[str]:
    if len(label) > 128:
        return []
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", label).casefold())


def ordered_name_parts(label: str) -> tuple[str, ...]:
    return _COMPOSITE.get("".join(_words(label)), ())


def _role(label: str) -> str | None:
    word = "".join(_words(label))
    if word in _ALIASES:
        return _ALIASES[word]
    for role, forms in _PERSON.items():
        if word in forms:
            return role
    if not 2 <= len(word) <= 32:
        return None
    roles = set()
    best = 3
    for role, forms in _PERSON.items():
        for form in forms:
            limit = 2 if len(form) >= 7 else 1
            distance = bounded_edit_distance(word, form, limit)
            if distance < best and distance <= limit:
                best, roles = distance, {role}
            elif distance == best and distance <= limit:
                roles.add(role)
    return roles.pop() if len(roles) == 1 else None


def label_roles(labels: Sequence[str]) -> dict[str, str]:
    """Broad or misspelled personal-name labels require the complementary role."""
    roles = {label: _role(label) for label in labels}
    counts = Counter(roles[label] for label in labels)
    pair = counts["given"] == counts["family"] == 1
    return {
        label: role
        for label, role in roles.items()
        if role is not None and counts[role] == 1 and (role == "context" or pair)
    }


def recognizable_headers(labels: Sequence[str]) -> bool:
    roles = label_roles(labels)
    return all(
        label in roles
        or ordered_name_parts(label)
        or bool(_HEADER_WORDS.intersection(_words(label)))
        for label in labels
    )
