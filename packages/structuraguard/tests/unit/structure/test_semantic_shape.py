"""Перестановка деклараций не является semantic disagreement."""

import pytest
from tests.unit.structure.test_execution import prepared

from structuraguard.parsers.builtin import DelimitedTextParser
from structuraguard.structure.hybrid import HybridStructureAnalyzer


@pytest.mark.anyio
async def test_reordered_fields_preserve_shape_but_changed_selection_does_not() -> None:
    request, _ = await prepared(
        DelimitedTextParser(), b"flag,name\ntrue,Alpha\nfalse,Beta\n"
    )
    plan = request.plan
    assert len(plan.fields) == 2
    reordered = plan.model_copy(update={"fields": tuple(reversed(plan.fields))})
    assert HybridStructureAnalyzer._shape(plan) == HybridStructureAnalyzer._shape(
        reordered
    )
    changed = plan.model_copy(
        update={
            "fields": (
                plan.fields[0],
                plan.fields[1].model_copy(update={"selector": plan.fields[0].selector}),
            )
        }
    )
    assert HybridStructureAnalyzer._shape(plan) != HybridStructureAnalyzer._shape(
        changed
    )
