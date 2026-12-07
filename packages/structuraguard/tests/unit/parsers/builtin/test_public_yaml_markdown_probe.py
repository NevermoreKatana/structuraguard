"""Нормативные YAML 1.2.2 и CommonMark примеры не теряются в detection."""

from __future__ import annotations

import pytest
from tests.unit.parsers.builtin._support import contexts_for, source_for

from structuraguard.exceptions import ParserError, SecurityPolicyError
from structuraguard.parsers import ParserRegistry
from structuraguard.parsers.builtin import YamlParser, builtin_text_parsers

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("filename", ("players.yaml", "players.txt"))
async def test_yaml_12_sequence_with_dash_on_own_line_keeps_all_scalar_lexemes(
    filename: str,
) -> None:
    # https://yaml.org/spec/1.2.2/#example-sequence-of-mappings
    content = (
        b"-\n  name: Mark McGwire\n  hr:   65\n  avg:  0.278\n"
        b"-\n  name: Sammy Sosa\n  hr:   63\n  avg:  0.288\n"
    )
    source = source_for(content, display_name=filename)
    probe, parse = contexts_for(source, content, batch_size=1)
    registry = ParserRegistry()
    registry.register_many((*builtin_text_parsers(), YamlParser()))
    async with registry.session() as session:
        parser = await session.select(source, probe)
        assert parser.adapter_id == "builtin.yaml"
        batches = [batch async for batch in parser.parse(source, parse)]
    assert [
        node.value.raw_value.value
        for batch in batches
        for node in batch.trees
        if node.value
    ] == [
        "name",
        "Mark McGwire",
        "hr",
        "65",
        "avg",
        "0.278",
        "name",
        "Sammy Sosa",
        "hr",
        "63",
        "avg",
        "0.288",
    ]
    assert batches[-1].is_last
    assert batches[-1].manifest is not None
    batches[-1].manifest.validate_batches(batches)


@pytest.mark.parametrize("filename", ("example.md", "example.txt", "misleading.yaml"))
async def test_commonmark_301_mixed_list_is_not_vetoed_by_yaml_probe(
    filename: str,
) -> None:
    # https://spec.commonmark.org/0.31.2/#example-301
    content = b"- foo\n- bar\n+ baz\n"
    source = source_for(content, display_name=filename)
    probe, parse = contexts_for(source, content, batch_size=1)
    assert not (await YamlParser().probe(source, probe)).supported
    registry = ParserRegistry()
    registry.register_many((*builtin_text_parsers(), YamlParser()))
    async with registry.session() as session:
        parser = await session.select(source, probe)
        assert parser.adapter_id == "builtin.markdown"
        batches = [batch async for batch in parser.parse(source, parse)]
    assert [line.text for batch in batches for line in batch.lines] == [
        "- foo",
        "- bar",
        "+ baz",
    ]
    assert batches[-1].is_last


@pytest.mark.parametrize(
    "content",
    (
        b"- name: first\n+ name: second\n",
        b"-\n  name: [unterminated\n",
        b"- *missing\n+ safe\n",
    ),
)
async def test_confirmed_yaml_errors_are_not_downgraded_as_markdown(
    content: bytes,
) -> None:
    source = source_for(content, display_name="misleading.md")
    with pytest.raises(ParserError) as failure:
        await YamlParser().probe(source, contexts_for(source, content)[0])
    assert failure.value.error_code == "PARSER_MALFORMED_INPUT"


@pytest.mark.parametrize("marker", (b"-", b"+"))
async def test_unsafe_yaml_tag_is_never_downgraded_to_markdown(marker: bytes) -> None:
    content = (
        b"- !!python/object/apply:os.system [DO_NOT_EXECUTE]\n" + marker + b" safe\n"
    )
    source = source_for(content, display_name="misleading.md")
    expected = SecurityPolicyError if marker == b"-" else ParserError
    with pytest.raises(expected) as failure:
        await YamlParser().probe(source, contexts_for(source, content)[0])
    assert failure.value.error_code == (
        "SECURITY_INPUT_REJECTED" if marker == b"-" else "PARSER_MALFORMED_INPUT"
    )
    assert "DO_NOT_EXECUTE" not in str(failure.value)
