"""Чужой CSV probe не должен отменять разбор корректных JSON containers."""

from __future__ import annotations

import json

import pytest
from tests.unit.parsers.builtin._support import collect, contexts_for, source_for

from structuraguard.exceptions import ParserError
from structuraguard.parsers import ParserRegistry
from structuraguard.parsers.builtin import (
    DelimitedDetectionOptions,
    DelimitedDialect,
    DelimitedTextParser,
    builtin_delimited_parsers,
    builtin_json_parsers,
)


@pytest.mark.anyio
@pytest.mark.parametrize("ending", ["\n", "\r\n"])
@pytest.mark.parametrize(
    "value",
    [
        'comma, tab\t newline\n quote" end',
        "O'Reilly; paid (test)",
        'comma, and "quoted" text',
    ],
)
async def test_mixed_jsonl_containers_survive_csv_probe(
    ending: str, value: str
) -> None:
    rows = [
        {"key": "00123", "value": "Иван 🧪 東京"},
        {"key": "00000", "value": value},
    ]
    content = (
        ending.join(json.dumps(row, ensure_ascii=False) for row in rows) + ending
    ).encode()
    source = source_for(
        content, display_name="events.jsonl", media_type="application/x-ndjson"
    )
    probe_context, parse_context = contexts_for(source, content)
    registry = ParserRegistry()
    registry.register_many((*builtin_delimited_parsers(), *builtin_json_parsers()))

    async with registry.session() as session:
        selected = await session.select(source, probe_context)
        assert selected.adapter_id == "builtin.json-lines"
        batches = tuple(
            [batch async for batch in selected.parse(source, parse_context)]
        )

    actual = [
        node.value.raw_value.value
        for batch in batches
        for node in batch.trees
        if node.raw_name == "value" and node.value is not None
    ]
    assert actual == [row["value"] for row in rows]
    assert sum(batch.record_count or 0 for batch in batches) == 2


@pytest.mark.anyio
async def test_json_looking_csv_fields_remain_delimited_input() -> None:
    content = b'{"a":1},one\n{"b":2},two\n'
    source = source_for(content, display_name="containers.csv", media_type="text/csv")
    probe_context, parse_context = contexts_for(source, content)
    parser = DelimitedTextParser()
    assert (await parser.probe(source, probe_context)).supported
    batches = await collect(parser, source, parse_context)
    assert [
        cell.value.raw_value.value
        for batch in batches
        for table in batch.tables
        for cell in table.cells
    ] == [
        '{"a":1}',
        "one",
        '{"b":2}',
        "two",
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "content", [b'a,b\n"unterminated,c\n', b'a,b\n"quoted"oops,c\n']
)
async def test_real_malformed_csv_still_raises(content: bytes) -> None:
    source = source_for(content, display_name="broken.csv", media_type="text/csv")
    probe_context, _ = contexts_for(source, content)
    with pytest.raises(ParserError) as failure:
        await DelimitedTextParser().probe(source, probe_context)
    assert failure.value.error_code == "PARSER_MALFORMED_INPUT"


@pytest.mark.anyio
async def test_explicit_csv_dialect_does_not_silently_defer_to_json() -> None:
    rows = [
        {"key": "1", "value": "first"},
        {"key": "2", "value": 'comma, and "quoted"'},
    ]
    content = ("\n".join(json.dumps(row) for row in rows) + "\n").encode()
    source = source_for(content, display_name="forced.csv", media_type="text/csv")
    probe_context, _ = contexts_for(source, content)
    parser = DelimitedTextParser(
        detection_options=DelimitedDetectionOptions(
            dialect_override=DelimitedDialect(delimiter=","),
        )
    )
    with pytest.raises(ParserError) as failure:
        await parser.probe(source, probe_context)
    assert failure.value.error_code == "PARSER_MALFORMED_INPUT"
