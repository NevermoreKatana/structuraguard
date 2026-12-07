"""Закрытая диагностика schema failures без значений и сообщений backend."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt, StrictStr, field_validator

from ._base import FrozenContract

LLMValidationStage = Literal[
    "provider_adapter",
    "provider_response",
    "structure_response",
    "structure_plan_compilation",
    "document_response",
    "document_grounding",
    "structure_plan_validation",
    "structure_plan_binding",
    "semantic_mapping_response",
]

# Произвольные extra keys и custom schema labels могут содержать restricted data.
_FIELDS = frozenset(
    [
        "schema_version",
        "group_id",
        "candidate_set_fingerprint",
        "tables",
        "columns",
        "relations",
        "source_id",
        "status",
        "selected_candidate_id",
        "selected_candidate_ids",
        "assessments",
        "candidate_id",
        "semantic_score",
        "reason_code",
        "review_required",
        "decision",
        "candidate_ids",
        "self_confidence",
        "plan",
        "kind",
        "root_ref",
        "header_row",
        "data_start_row",
        "data_end_row",
        "footer_start_row",
        "repeated_header_rows",
        "scope",
        "fields",
        "entities",
        "field_id",
        "semantic_name",
        "semantic_type",
        "locale_hint",
        "source_refs",
        "selector",
        "index",
        "offset",
        "path",
        "value_source",
        "delimiter",
        "target",
        "key_equals",
        "entity_id",
        "entity_type",
        "parent_entity_id",
        "field_ids",
        "records",
        "operation",
        "name",
        "occurrence",
        "value",
        "output_json",
        "request_id",
        "response_schema_id",
        "response_schema_version",
        "prompt",
        "prompt_fingerprint",
        "provider_id",
        "provider_version",
        "model_id",
        "validated_plan",
        "plan_fingerprint",
        "spans",
        "quote",
        "start",
        "end",
        "anchor",
        "ref",
        "chunk_fingerprint",
        "unresolved_refs",
        "*",
    ]
)
_CONSTRAINTS = frozenset(
    [
        "missing",
        "extra_forbidden",
        "string_type",
        "string_pattern_mismatch",
        "string_too_short",
        "string_too_long",
        "literal_error",
        "enum",
        "int_type",
        "int_parsing",
        "int_from_float",
        "float_type",
        "float_parsing",
        "decimal_type",
        "decimal_parsing",
        "bool_type",
        "tuple_type",
        "list_type",
        "dict_type",
        "model_type",
        "model_attributes_type",
        "union_tag_invalid",
        "union_tag_not_found",
        "greater_than",
        "greater_than_equal",
        "less_than",
        "less_than_equal",
        "too_short",
        "too_long",
        "finite_number",
        "json_invalid",
        "value_error",
        "schema_constraint",
        "max_response_bytes",
        "response_type",
        "response_binding",
        "plan_rejected",
        "semantic_type_conversion",
        "cell_missing",
        "repeated_header_mismatch",
        "plan_binding",
        "selector_fields",
        "candidate_kind",
        "allowed_locale",
        "entity_grouping",
        "tabular_rows_only",
        "root_scope",
        "single_tree_root",
        "exact_quote",
        "unique_spans",
        "unique_entity_id",
        "unique_field_name",
    ]
)


class LLMSchemaViolation(FrozenContract):
    """Переносимые stage/path/constraint; неизвестные имена заменяются на `*`.

    Диагностика описывает место обнаружения ошибки, а не виновника upstream.
    Строки вне закрытых словарей, input/ctx/msg и raw response не сохраняются.
    """

    stage: LLMValidationStage
    path: Annotated[
        tuple[
            Annotated[StrictStr, Field(max_length=128)]
            | Annotated[StrictInt, Field(ge=0, le=1000000)],
            ...,
        ],
        Field(max_length=32),
    ] = ()
    constraint: Annotated[StrictStr, Field(max_length=128)] = "schema_constraint"

    @field_validator("path")
    @classmethod
    def _path(cls, value: tuple[str | int, ...]) -> tuple[str | int, ...]:
        return tuple(v if isinstance(v, int) or v in _FIELDS else "*" for v in value)

    @field_validator("constraint")
    @classmethod
    def _constraint(cls, value: str) -> str:
        return value if value in _CONSTRAINTS else "schema_constraint"
