"""Закрытое связывание ISO timestamps с известным SQL temporal type."""

import re
from datetime import UTC, datetime, timedelta

from structuraguard.contracts.common import (
    DateTimeScalar,
    NormalizedScalar,
    StringScalar,
)
from structuraguard.contracts.database import ColumnCatalog, DatabaseType

_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?"
)


def timestamp_type_supported(data_type: DatabaseType) -> bool:
    """Не принимать неизвестный typmod, domain и округляемый timestamp(n)."""
    if (
        data_type.type_kind not in {None, "builtin"}
        or data_type.canonical_type != "datetime"
    ):
        return False
    native = data_type.native_type.casefold()
    return (
        data_type.timezone is True
        and native in {"timestamp with time zone", "timestamptz"}
    ) or (
        data_type.timezone is False
        and native in {"timestamp without time zone", "timestamp"}
    )


def parse_timestamp(text: str) -> datetime | None:
    """Принимать целую ISO запись с секундами; не исправлять дату или offset."""
    if len(text) > 32 or _TIMESTAMP.fullmatch(text) is None or text.endswith("-00:00"):
        return None
    try:
        result = datetime.fromisoformat(text)
        if result.tzinfo is not None:
            result.astimezone(UTC)
    except (ValueError, OverflowError):
        return None
    return result


def timestamp_value(text: str, data_type: DatabaseType) -> datetime | None:
    """Связать строку с зоной цели, не назначая отсутствующую timezone.

    Беззонный TIMESTAMP хранит wall time; явный UTC допустим без сдвига часов.
    Ненулевой offset нельзя молча отбросить. TIMESTAMPTZ требует явную зону.
    """
    if not timestamp_type_supported(data_type):
        return None
    parsed = parse_timestamp(text)
    if parsed is None:
        return None
    if data_type.timezone is True:
        return parsed.astimezone(UTC) if parsed.tzinfo is not None else None
    if parsed.tzinfo is not None and parsed.utcoffset() != timedelta(0):
        return None
    return parsed.replace(tzinfo=None)


def timestamp_scalar(
    column: ColumnCatalog, value: NormalizedScalar
) -> NormalizedScalar:
    """Канонизировать только известную сериализацию, сохраняя исходный snapshot."""
    if column.inspection is None or not isinstance(value, StringScalar):
        return value
    parsed = timestamp_value(value.value, column.inspection.data_type)
    if parsed is None:
        return value
    if parsed.tzinfo is not None:
        return DateTimeScalar(value=parsed)
    return StringScalar(value=parsed.isoformat(timespec="microseconds"))
