"""Извлечение безопасной причины из локального Pydantic validator."""

from pydantic import ValidationError

from structuraguard.contracts.execution import ParseExecutionIssue
from structuraguard.contracts.llm import LLMErrorCode
from structuraguard.contracts.llm_diagnostics import (
    LLMSchemaViolation,
    LLMValidationStage,
)
from structuraguard.exceptions import LLMProviderError


def schema_failure(
    stage: LLMValidationStage,
    error: ValidationError | None = None,
    *,
    path: tuple[str | int, ...] = (),
    constraint: str = "schema_constraint",
    execution_issue: ParseExecutionIssue | None = None,
) -> LLMProviderError:
    """Вернуть typed failure без input, ctx, backend msg и exception chain."""
    if error is not None:
        issue = error.errors(
            include_input=False, include_context=False, include_url=False
        )[0]
        path = (
            *path,
            *tuple(
                part
                if (isinstance(part, str) and len(part) <= 128)
                or (isinstance(part, int) and 0 <= part <= 1000000)
                else "*"
                for part in issue["loc"][:32]
            ),
        )[:32]
        constraint = issue["type"]
    return LLMProviderError(
        LLMErrorCode.SCHEMA_VIOLATION,
        execution_issue=execution_issue,
        schema_violation=LLMSchemaViolation(
            stage=stage, path=path, constraint=constraint
        ),
    )
