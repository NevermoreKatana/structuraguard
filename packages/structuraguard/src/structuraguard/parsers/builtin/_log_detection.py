"""Bounded ISO syslog envelope; сообщение остаётся непрозрачным текстом."""

import re
from datetime import datetime

ISO_SYSLOG_EVENT = re.compile(
    r"^(?P<timestamp>[0-9]{4}-[0-9]{2}-[0-9]{2}[ T]"
    r"[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,9})?(?:Z|[+-][0-9]{2}:[0-9]{2})?)"
    r"[ \t]+(?P<host>[A-Za-z0-9_.-]{1,255})"
    r"[ \t]+(?P<service>[A-Za-z0-9_./-]{1,128})"
    r"(?:\[(?P<pid>[0-9]{1,20})\])?:[ \t]+"
)


def has_syslog_envelopes(lines: tuple[str, ...]) -> bool:
    """Подтвердить повторяемый envelope, включая перенос JSON-сообщения.

    Это только выбор LOG adapter: JSON не исправляется и не объявляется
    валидным. Соседние физические строки сохраняются для проверки плана.
    """

    candidates = tuple(line for line in lines if line.strip())
    starts = [
        index
        for index, line in enumerate(candidates)
        if ISO_SYSLOG_EVENT.match(line) is not None
    ]
    if len(starts) < 2 or starts[0] != 0:
        return False
    for start, end in zip(starts, [*starts[1:], len(candidates)], strict=True):
        if end - start == 1:
            continue
        if end - start > 64:
            return False
        envelope = ISO_SYSLOG_EVENT.match(candidates[start])
        assert envelope is not None
        # Произвольный абзац после события не доказывает продолжение LOG.
        if not candidates[start][envelope.end() :].lstrip().startswith("{"):
            return False
        if not candidates[end - 1].rstrip().endswith("}"):
            return False
    return True


def single_envelope(line: str) -> bool:
    envelope = ISO_SYSLOG_EVENT.match(line)
    if envelope is None or not line[envelope.end() :].strip():
        return False
    try:
        return datetime.fromisoformat(envelope["timestamp"]).utcoffset() is not None
    except ValueError:
        return False


def single_syslog(display_name: str, lines: tuple[str, ...], *, complete: bool) -> bool:
    """Однострочная выдержка .log с полным ISO envelope (host/service/PID)."""
    return (
        complete
        and display_name.casefold().endswith(".log")
        and len(lines) == 1
        and single_envelope(lines[0])
    )
