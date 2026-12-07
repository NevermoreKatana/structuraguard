"""Проверенные продолжения событий при дублировании префикса сборщиком логов."""

import json
from typing import Literal

from ._log_detection import ISO_SYSLOG_EVENT


def envelope_parts(line: str) -> tuple[str, str] | None:
    match = ISO_SYSLOG_EVENT.match(line)
    if match is None:
        return None
    # После ':' лишь один разделитель принадлежит транспорту. Отступ File/source
    # и каретка в Python traceback являются частью исходного сообщения.
    end = line.index(":", match.start("service") + len(match["service"])) + 2
    return line[:end], line[end:]


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _invalid_constant(_: str) -> None:
    raise ValueError


def _escape_literal_lf(body: str) -> str:
    if "\n" not in body:
        return body
    quoted = escaped = False
    result: list[str] = []
    for char in body:
        if quoted and char == "\n" and not escaped:
            result.append("\\n")
            continue
        result.append(char)
        if escaped:
            escaped = False
        elif quoted and char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
    return "".join(result)


def _json_state(body: str) -> Literal["complete", "open", "invalid"]:
    try:
        # Only a physical LF is an allowed literal control in a string.
        # Escaping it for the syntax check keeps json.loads strict for other C0.
        value = json.loads(
            _escape_literal_lf(body),
            parse_float=str,
            parse_int=str,
            parse_constant=_invalid_constant,
            object_pairs_hook=_unique,
        )
        if "\\u" in body:
            # Reject unpaired surrogates in keys and values, as the executor does.
            json.dumps(value, ensure_ascii=False).encode("utf-8")
    except json.JSONDecodeError as exc:
        return "open" if exc.msg.startswith("Unterminated string") else "invalid"
    except (ValueError, RecursionError):
        return "invalid"
    return "complete" if isinstance(value, dict) else "invalid"
