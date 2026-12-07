"""SQLite REAL хранит binary64, а не PostgreSQL float4; проверяем реальный engine."""

import sqlite3
from pathlib import Path

import pytest

from structuraguard.contracts.common import NumberScalar
from structuraguard.contracts.constraint_validation import (
    ConstraintTablePolicy,
    ConstraintValidationPolicy,
)
from structuraguard.contracts.database import (
    CatalogColumnRef,
    DatabaseInspectionRequest,
)
from structuraguard.contracts.record_validation import (
    ValidationCell,
    ValidationDataset,
    ValidationRecord,
)
from structuraguard.database import SQLiteDatabaseAdapter, SQLiteTarget
from structuraguard.domain.constraint_values import field_codes
from structuraguard.validation import DatabaseConstraintValidator


@pytest.mark.integration
@pytest.mark.anyio
@pytest.mark.parametrize("value", [1e40, -1e40, 1e100, -1e100, 1e308, -1e308])
async def test_sqlite_real_validation_matches_actual_binary64_roundtrip(
    tmp_path: Path, value: float
) -> None:
    path = tmp_path / "real64.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE measurements(value REAL NOT NULL)")
        connection.execute("INSERT INTO measurements(value) VALUES(?)", (value,))
        assert connection.execute(
            "SELECT value,typeof(value) FROM measurements"
        ).fetchone() == (value, "real")
    target = SQLiteTarget(
        path=path, target_id="real64", include_tables=("measurements",)
    )
    catalog = await SQLiteDatabaseAdapter(target).inspect(
        DatabaseInspectionRequest(
            target_id=target.target_id,
            target_policy_fingerprint=target.policy_fingerprint,
        )
    )
    table = catalog.schemas[0].tables[0]
    column = table.columns[0]
    policy = ConstraintValidationPolicy(
        target_id=catalog.target_id,
        target_policy_fingerprint=catalog.target_policy_fingerprint,
        database_fingerprint=catalog.database_fingerprint,
        tables=(ConstraintTablePolicy(table_id=table.table_id),),
        allow_columns=(
            CatalogColumnRef(table_id=table.table_id, column_id=column.column_id),
        ),
    )
    scalar = NumberScalar(value=value)
    data = ValidationDataset(
        records=(
            ValidationRecord(
                record_id="measurement",
                collection_id=table.table_id,
                values=(ValidationCell(field_id=column.column_id, value=scalar),),
            ),
        )
    )
    report = await DatabaseConstraintValidator(policy).validate(data, catalog=catalog)
    assert report.accepted, report.issues
    # У PostgreSQL REAL остаётся прежняя конечная граница binary32.
    assert field_codes(column, scalar, "postgresql") == ("DB_NUMERIC_BOUNDS",)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT value FROM measurements").fetchall() == [
            (value,)
        ]
