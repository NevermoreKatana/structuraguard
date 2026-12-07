"""Opt-in semantic conversion сохраняет raw и проверяется physical replay."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from pydantic import TypeAdapter
from tests.unit.structure.test_execution import execution_context, prepared, stream

from structuraguard.contracts import ValidationDecision
from structuraguard.contracts.execution import ParsePlanOptions
from structuraguard.contracts.normalized import NormalizedBatch
from structuraguard.contracts.parsing import ParsePlan
from structuraguard.contracts.provenance import ProvenancePolicy
from structuraguard.parsers.builtin import DelimitedTextParser
from structuraguard.structure import ParsePlanExecutor, ParsePlanValidator
from structuraguard.validation import ProvenanceValidator


@pytest.mark.anyio
@pytest.mark.parametrize("enabled", (False, True))
async def test_boolean_and_number_keep_source_evidence(enabled: bool) -> None:
    request, batches = await prepared(
        DelimitedTextParser(), b"flag,count\ntrue,1\nfalse,2\n"
    )
    raw = request.plan.model_dump(
        exclude={"fingerprint", "analysis", "final_assessment"}
    )
    raw["fields"] = tuple(
        field.model_copy(update={"semantic_type": kind}).model_dump()
        for field, kind in zip(request.plan.fields, ("boolean", "integer"), strict=True)
    )
    plan: ParsePlan = TypeAdapter(ParsePlan).validate_python(raw)
    request = request.model_copy(update={"plan": plan})
    options = ParsePlanOptions(normalize_semantic_types=enabled)
    validation = await ParsePlanValidator(options=options).validate_source(
        request, stream(batches)
    )
    assert validation.decision is ValidationDecision.ACCEPTED
    assert validation.validated_plan is not None
    output = tuple(
        [
            batch
            async for batch in ParsePlanExecutor(options=options).execute(
                stream(batches), validation.validated_plan, execution_context(request)
            )
        ]
    )
    values = [
        v for b in output for r in b.records for e in r.entities for v in e.values
    ]
    assert [v.raw_value.value for v in values] == ["true", "1", "false", "2"]
    assert [v.normalized_value.kind for v in values] == (
        ["boolean", "integer", "boolean", "integer"] if enabled else ["string"] * 4
    )
    assert values[0].transformations == (("parse_boolean",) if enabled else ())
    report = await ProvenanceValidator(
        policy=ProvenancePolicy(), parse_options=options
    ).validate(
        output,
        source_batches=batches,
        plan=validation.validated_plan,
        context=execution_context(request),
        generated_at=datetime.now(UTC),
    )
    assert report.invalid_records == 0
    assert report.valid_records == 2
    assert report.verified_values == 4
    if enabled:
        from tests.fakes.loading import dry_run_case
        from tests.fakes.mapping import catalog, column, table

        from structuraguard.contracts.loading import ParseReplayEvidence
        from structuraguard.exceptions import LoadError
        from structuraguard.loading.projection import prepare as prepare_load

        manifest = output[-1].manifest
        assert manifest is not None
        fields = manifest.semantic_schema
        db = catalog(table("records", *(column(f.field_name) for f in fields)))
        snapshot, _ = await dry_run_case(
            db, (), table_name="records", supplied_batches=output
        )
        with pytest.raises(LoadError, match="DRY_RUN_PROVENANCE_UNVERIFIED"):
            await prepare_load(snapshot)
        evidence = ParseReplayEvidence(
            source_batches=batches,
            plan=validation.validated_plan,
            context=execution_context(request),
            options=options,
        )
        verified = snapshot.model_copy(update={"parse_evidence": evidence})
        loaded = await prepare_load(verified)
        assert len(loaded.data.records) == 2
        forged = verified.model_copy(
            update={
                "parse_evidence": evidence.model_copy(
                    update={"options": ParsePlanOptions()}
                )
            }
        )
        with pytest.raises(LoadError, match="DRY_RUN_PROVENANCE_UNVERIFIED"):
            await prepare_load(forged)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "value,kind",
    (
        ("yesmaybe", "boolean"),
        ("001", "integer"),
        ("001", "decimal"),
        ("001", "number"),
        ("1,234", "number"),
    ),
)
async def test_invalid_or_lossy_conversion_is_rejected(value: str, kind: str) -> None:
    request, batches = await prepared(
        DelimitedTextParser(), f"flag;count\n{value};1\n{value};2\n".encode()
    )
    raw = request.plan.model_dump(
        exclude={"fingerprint", "analysis", "final_assessment"}
    )
    raw["fields"] = tuple(
        f.model_copy(
            update={"semantic_type": kind if index == 0 else "string"}
        ).model_dump()
        for index, f in enumerate(request.plan.fields)
    )
    request = request.model_copy(
        update={"plan": TypeAdapter(ParsePlan).validate_python(raw)}
    )
    result = await ParsePlanValidator(
        options=ParsePlanOptions(normalize_semantic_types=True)
    ).validate_source(request, stream(batches))
    assert result.validated_plan is None


@pytest.mark.anyio
async def test_conversion_policy_is_bound_to_validation() -> None:
    from structuraguard.exceptions import ParseExecutionError

    request, batches = await prepared(
        DelimitedTextParser(), b"flag,count\ntrue,1\nfalse,2\n"
    )
    validation = await ParsePlanValidator(
        options=ParsePlanOptions(normalize_semantic_types=True)
    ).validate_source(request, stream(batches))
    assert validation.validated_plan is not None
    with pytest.raises(ParseExecutionError, match="PARSE_PLAN_INVALID"):
        _ = [
            batch
            async for batch in ParsePlanExecutor().execute(
                stream(batches), validation.validated_plan, execution_context(request)
            )
        ]


@pytest.mark.anyio
async def test_declared_bcp47_locale_is_used_for_decimal_conversion() -> None:
    from decimal import Decimal

    request, batches = await prepared(
        DelimitedTextParser(), b"amount;count\n1,25;1\n2,50;2\n"
    )
    raw = request.plan.model_dump(
        exclude={"fingerprint", "analysis", "final_assessment"}
    )
    raw["fields"] = tuple(
        f.model_copy(
            update={
                "semantic_type": "decimal" if index == 0 else "string",
                "locale_hint": "ru-RU",
            }
        ).model_dump()
        for index, f in enumerate(request.plan.fields)
    )
    request = request.model_copy(
        update={"plan": TypeAdapter(ParsePlan).validate_python(raw)}
    )
    options = ParsePlanOptions(normalize_semantic_types=True)
    validation = await ParsePlanValidator(options=options).validate_source(
        request, stream(batches)
    )
    assert validation.validated_plan is not None
    output = [
        b
        async for b in ParsePlanExecutor(options=options).execute(
            stream(batches), validation.validated_plan, execution_context(request)
        )
    ]
    assert [
        r.entities[0].values[0].normalized_value.value
        for b in output
        for r in b.records
    ] == [Decimal("1.25"), Decimal("2.50")]


@pytest.mark.anyio
async def test_casefold_offset_and_number_preserve_replay_and_numeric_evidence() -> (
    None
):
    from tests.fakes.mapping import column

    from structuraguard.mapping._compatibility import type_compatibility
    from structuraguard.profiling import NormalizedDataProfiler

    request, batches = await prepared(
        DelimitedTextParser(),
        b"flag,created,amount\nTRUE,2026-01-10 15:00:00+03:00,1.25\nFalse,2026-01-11T12:00:00+00:00,2.50\n",
    )
    raw = request.plan.model_dump(
        exclude={"fingerprint", "analysis", "final_assessment"}
    )
    raw["fields"] = tuple(
        f.model_copy(update={"semantic_type": kind}).model_dump()
        for f, kind in zip(
            request.plan.fields, ("boolean", "datetime", "number"), strict=True
        )
    )
    request = request.model_copy(
        update={"plan": TypeAdapter(ParsePlan).validate_python(raw)}
    )
    options = ParsePlanOptions(normalize_semantic_types=True)
    result = await ParsePlanValidator(options=options).validate_source(
        request, stream(batches)
    )
    assert result.validated_plan is not None
    output = tuple(
        [
            batch
            async for batch in ParsePlanExecutor(options=options).execute(
                stream(batches), result.validated_plan, execution_context(request)
            )
        ]
    )
    first = output[0].records[0].entities[0].values
    assert first[0].transformations == ("casefold_boolean", "parse_boolean")
    assert first[1].transformations == (
        "canonicalize_datetime",
        "normalize_utc_offset",
        "parse_datetime",
    )
    assert first[1].normalized_value.value == datetime(2026, 1, 10, 12, tzinfo=UTC)
    assert first[2].normalized_value.kind == "decimal"
    report = await ProvenanceValidator(
        policy=ProvenancePolicy(), parse_options=options
    ).validate(
        output,
        source_batches=batches,
        plan=result.validated_plan,
        context=execution_context(request),
        generated_at=datetime.now(UTC),
    )
    assert report.invalid_records == 0 and report.verified_values == 6

    async def replay() -> AsyncIterator[NormalizedBatch]:
        for batch in output:
            yield batch

    profile = await NormalizedDataProfiler().profile(replay())
    amount = next(f for f in profile.fields if f.field.field_name == "amount")
    assert "declared_type_conflict" not in amount.inference.reasons
    assert type_compatibility(amount, column("amount", "decimal")).blockers == ()
