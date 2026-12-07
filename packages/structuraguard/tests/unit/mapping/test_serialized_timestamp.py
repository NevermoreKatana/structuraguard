"""Полные timestamps связываются с SQL типом без угадывания зоны и округления."""

from datetime import UTC, datetime

import pytest
from tests.fakes.mapping import column, profile, table

from structuraguard.contracts.common import StringScalar
from structuraguard.contracts.database import (
    ColumnCatalog,
    ColumnInspectionMetadata,
    DatabaseType,
)
from structuraguard.domain.constraint_values import field_codes
from structuraguard.mapping._compatibility import type_compatibility


def timestamp_column(
    *, timezone: bool = False, native: str | None = None
) -> ColumnCatalog:
    return column("datetime", "datetime").model_copy(
        update={
            "inspection": ColumnInspectionMetadata(
                ordinal_position=0,
                data_type=DatabaseType(
                    canonical_type="datetime",
                    timezone=timezone,
                    native_type=native
                    or (
                        "timestamp with time zone"
                        if timezone
                        else "timestamp without time zone"
                    ),
                ),
            ),
        }
    )


@pytest.mark.parametrize(
    "text",
    [
        "2026-11-03T00:00:28",
        "2026-11-03 00:00:28.799330",
        "2026-11-03T00:00:28.799330+00:00",
        "2026-11-03T00:00:28Z",
    ],
)
def test_full_timestamp_without_timezone_is_validated_losslessly(text: str) -> None:
    assert field_codes(timestamp_column(), StringScalar(value=text), "postgresql") == ()


@pytest.mark.parametrize(
    "text",
    [
        "2026-11-04",
        "00:00:28.799330",
        "Send file",
        "2026-02-30T00:00:00",
        "2026-11-03T00:00:28.7993301",
        "2026-11-03T00:00:28+03:00",
        "2026-11-03T00:00:28-00:00",
        "2026-11-03T00:00:28+00:99",
    ],
)
def test_timestamp_without_timezone_rejects_incomplete_or_lossy_input(
    text: str,
) -> None:
    assert field_codes(timestamp_column(), StringScalar(value=text), "postgresql")


@pytest.mark.parametrize(
    "text", ["2026-11-03T03:00:28.799330+03:00", "2026-11-03T00:00:28.799330Z"]
)
def test_timestamptz_normalizes_equivalent_instants(text: str) -> None:
    from structuraguard.domain.constraint_values import database_scalar, database_value

    target = timestamp_column(timezone=True)
    raw = StringScalar(value=text)
    assert field_codes(target, raw, "postgresql") == ()
    assert database_scalar(target, raw).value == datetime(
        2026, 11, 3, 0, 0, 28, 799330, UTC
    )
    assert database_value(target, raw) == datetime(2026, 11, 3, 0, 0, 28, 799330, UTC)


def test_timestamp_database_keys_and_parameters_have_one_canonical_value() -> None:
    from sqlalchemy import DateTime

    from structuraguard.database._constraint_queries import _relation
    from structuraguard.domain.constraint_values import database_scalar, database_value

    target = timestamp_column()
    forms = [
        "2026-11-03T00:00:28Z",
        "2026-11-03 00:00:28.000000",
        "2026-11-03T00:00:28+00:00",
    ]
    assert len({database_scalar(target, StringScalar(value=v)) for v in forms}) == 1
    assert {database_value(target, StringScalar(value=v)) for v in forms} == {
        datetime(2026, 11, 3, 0, 0, 28)
    }
    relation = _relation(table("logs", target), (target.column_id,))
    assert isinstance(relation.c.datetime.type, DateTime)
    assert relation.c.datetime.type.timezone is False


@pytest.mark.parametrize("timezone", [False, True])
def test_timestamp_precision_modifier_is_not_silently_rounded(timezone: bool) -> None:
    native = (
        "timestamp(3) with time zone" if timezone else "timestamp(3) without time zone"
    )
    target = timestamp_column(timezone=timezone, native=native)
    assert field_codes(
        target, StringScalar(value="2026-11-03T00:00:28.799330Z"), "postgresql"
    )


@pytest.mark.parametrize(
    "text",
    [
        "2026-11-03T00:00:28",
        "2026-11-03T00:00:28-00:00",
        "0001-01-01T00:00:00+00:01",
        "9999-12-31T23:59:59-00:01",
        "2026-11-03T00:00:28.7993301Z",
        "2026-11-04",
        "Send file",
    ],
)
def test_timestamptz_requires_valid_complete_in_range_instant(text: str) -> None:
    assert field_codes(
        timestamp_column(timezone=True), StringScalar(value=text), "postgresql"
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "text,timezone",
    [
        ("2026-11-03T00:00:28.799330+00:00", False),
        ("2026-11-03 00:00:28.799330", False),
        ("2026-11-03T03:00:28.799330+03:00", True),
    ],
)
async def test_full_serialized_timestamp_is_an_admissible_mapping(
    text: str, timezone: bool
) -> None:
    field = (await profile({"datetime": StringScalar(value=text)})).fields[0]
    result = type_compatibility(field, timestamp_column(timezone=timezone))
    assert result.status == "compatible"
    assert result.score == 1
    assert not result.blockers


@pytest.mark.anyio
@pytest.mark.parametrize(
    "text", ["2026-11-04", "Send file", "2026-11-03T03:00:28+03:00"]
)
async def test_date_or_message_cannot_be_confirmed_as_timestamp(text: str) -> None:
    field = (await profile({"datetime": StringScalar(value=text)})).fields[0]
    assert type_compatibility(field, timestamp_column()).status != "compatible"


@pytest.mark.anyio
async def test_mapping_validator_accepts_same_complete_timestamp_evidence() -> None:
    from structuraguard.contracts.mapping_rules import MappingIssueLocation
    from structuraguard.contracts.mapping_validation import MappingValidationOptions
    from structuraguard.mapping._validation_report import Issues
    from structuraguard.mapping._validation_types import check_type

    field = (
        await profile({"datetime": StringScalar(value="2026-11-03T00:00:28.799330Z")})
    ).fields[0]
    issues = Issues(MappingValidationOptions())
    check_type(
        timestamp_column(),
        "unresolved",
        field,
        "postgresql",
        MappingIssueLocation(),
        issues,
    )
    assert not issues.entries
