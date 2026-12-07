"""Границы событий серверных журналов и трассировок по физическим строкам."""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from ._log_detection import ISO_SYSLOG_EVENT, has_syslog_envelopes
from ._wrapped_log import _json_state, envelope_parts

_MAX_CHARS = 32768
_MAX_LINES = 64

_NGINX = re.compile(
    r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d "
    r"\[(?:debug|info|notice|warn|error|crit|alert|emerg)\] \d+#\d+:"
)
_SYSLOG = re.compile(
    r"^(?:<[0-9]{1,3}>)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r" +[0-9]{1,2} \d\d:\d\d:\d\d [\w.-]{1,255} [\w./-]{1,128}(?:\[\d+\])?: "
)
_ACCESS = re.compile(
    r"^\S{1,255} \S{1,255} \S{1,255} \[\d{2}/[A-Za-z]{3}/\d{4}:\d\d:\d\d:\d\d [+-]\d{4}\] "
    r'"[^"\r\n]{1,4096}" [0-9]{3} (?:[0-9]+|-)(?: |$)'
)
_PHP = re.compile(
    r"^(?:\[[^\]\r\n]{1,80}\] )?PHP (?:Fatal error|Warning|Notice|Parse error|Deprecated):"
)
_JAVA = re.compile(
    r'^(?:Exception in thread "[^"]{1,128}" )?(?:[\w$]+\.)+[\w$]*(?:Exception|Error)(?::|$)'
)
_PY_FRAME = re.compile(r'^\s*File ".+", line [0-9]+')
_RB_FRAME = re.compile(r"^\s*(?:\d+: )?from .+:\d+:in ")
_PY_END = re.compile(r"^(?:\w+\.)*[A-Za-z_]\w*(?::.*)?$")
_RB_END = re.compile(r":\d+:in .+\([\w:]+\)$")
_GO_FRAME = re.compile(r"^[^\s()]+(?:\([^)]*\)[\w.]*)?\(.*\)$")
_LUA_FRAME = re.compile(r"^\s*(?:\[C\]|.+:\d+): in ")
_PY_HEADER = "Traceback (most recent call last):"
_PY_CHAIN = {
    "During handling of the above exception, another exception occurred:",
    "The above exception was the direct cause of the following exception:",
}


def application_anchor(line: str) -> str | None:
    if line.rstrip() == "concurrent.futures.process._RemoteTraceback:":
        return "remote_traceback"
    if line == _PY_HEADER:
        return "traceback"
    if _PHP.match(line):
        return "php"
    if _JAVA.match(line):
        return "java"
    if line.startswith(("panic: ", "fatal error: ")):
        return "go"
    if _NGINX.match(line):
        return "lua" if "lua" in line else "nginx"
    if _SYSLOG.match(line) or _ACCESS.match(line):
        return "access"
    return None


@dataclass(slots=True)
class TracebackState:
    """Отличать кадры Python/Ruby, конечное исключение и явно связанную цепочку."""

    frame: bool = False
    terminal: bool = False
    needs_header: bool = False

    needs_quote: bool = False
    quote: str = ""

    @classmethod
    def start(cls, kind: str) -> "TracebackState | None":
        if kind in {"traceback", "remote_traceback"}:
            return cls(needs_quote=kind == "remote_traceback")
        return None

    @property
    def complete(self) -> bool:
        return self.terminal and not self.quote

    def consume(self, line: str) -> bool:
        if not line.strip():
            return True
        if self.needs_quote:
            if line not in {"'" * 3, '"' * 3}:
                return False
            self.quote = line
            self.needs_quote, self.needs_header = False, True
            return True
        if self.needs_header:
            if line != _PY_HEADER:
                return False
            self.frame, self.needs_header = False, False
            return True
        if self.terminal:
            if self.quote:
                if line != self.quote:
                    return False
                self.quote = ""
                return True
            if line not in _PY_CHAIN:
                return False
            self.terminal, self.needs_header = False, True
            return True
        if _PY_FRAME.match(line) or _RB_FRAME.match(line):
            self.frame = True
            return True
        if self.frame and (_PY_END.fullmatch(line) or _RB_END.search(line)):
            self.terminal = True
            return True
        return self.frame and line[:1].isspace()


def _continuation(kind: str, line: str) -> bool:
    if kind == "php":
        return bool(
            line == "Stack trace:"
            or re.match(r"^#\d+ ", line)
            or line.lstrip().startswith("thrown in ")
        )
    if kind == "java":
        stripped = line.lstrip()
        return bool(
            stripped.startswith(("at ", "Caused by: ", "Suppressed: "))
            or re.fullmatch(r"\.\.\. \d+ (?:common frames omitted|more)", stripped)
        )
    if kind == "go":
        return bool(
            not line
            or line.startswith(("\t", "created by "))
            or re.fullmatch(r"goroutine \d+ \[.+\]:", line)
            or _GO_FRAME.fullmatch(line)
        )
    if kind == "lua":
        return bool(
            line == "stack traceback:"
            or re.fullmatch(r"coroutine \d+:", line)
            or _LUA_FRAME.match(line)
        )
    return False


def _confirmed(kind: str, record: Sequence[str]) -> bool:
    if kind == "java":
        return any(s.lstrip().startswith("at ") for s in record[1:])
    if kind == "go":
        return any(s.startswith("goroutine ") for s in record[1:]) and any(
            s.startswith("\t") for s in record[1:]
        )
    return True


def application_records(lines: Sequence[str]) -> tuple[tuple[int, ...], ...] | None:
    """Принять только непрерывный источник с известным началом каждой записи."""
    if not lines:
        return None
    records: list[tuple[int, ...]] = []
    start = 0
    kind = application_anchor(lines[0])
    if kind is None:
        if ISO_SYSLOG_EVENT.match(lines[0]) is None:
            return None
        kind = "syslog"
    wrapped = continuations(lines)
    has_application = kind != "syslog" or any(wrapped)
    trace = TracebackState.start(kind)
    for index in range(1, len(lines)):
        if wrapped[index]:
            continue
        line = lines[index]
        if trace is not None and trace.consume(line):
            continue
        anchor = application_anchor(line)
        if anchor is None and ISO_SYSLOG_EVENT.match(line):
            anchor = "syslog"
        if anchor is None:
            if not _continuation(kind, line):
                return None
            continue
        if (trace and not trace.complete) or not _confirmed(kind, lines[start:index]):
            return None
        records.append(tuple(range(start, index)))
        start, kind = index, anchor
        has_application |= kind != "syslog"
        trace = TracebackState.start(kind)
    if (
        not has_application
        or (trace and not trace.complete)
        or not _confirmed(kind, lines[start:])
    ):
        return None
    records.append(tuple(range(start, len(lines))))
    return tuple(records)


def has_log_envelopes(lines: tuple[str, ...]) -> bool:
    return has_syslog_envelopes(lines) or application_records(lines) is not None


class WrappedRecords[T]:
    """Буфер только для незавершённого события с точным повтором envelope."""

    def __init__(self, text: Callable[[T], str]) -> None:
        self.text = text
        self.pending: list[T] = []
        self.prefix = ""
        self.trace: TracebackState | None = None
        self.bodies: list[str] = []
        self.chars = 0

    def _flush(self, complete: bool) -> list[tuple[T, bool]]:
        result = [(item, complete and i > 0) for i, item in enumerate(self.pending)]
        self.pending.clear()
        self.bodies.clear()
        self.chars = 0
        self.trace = None
        return result

    def finish(self) -> list[tuple[T, bool]]:
        return self._flush(self.trace is not None and self.trace.complete)

    def push(self, item: T) -> list[tuple[T, bool]]:
        line = self.text(item)
        parts = envelope_parts(line)
        if not parts:
            return [*self.finish(), (item, False)]
        prefix, body = parts
        if self.pending and prefix == self.prefix:
            within_limit = (
                len(self.pending) < _MAX_LINES and self.chars + len(line) <= _MAX_CHARS
            )
            if self.trace is not None:
                previous_terminal = self.trace.terminal
                if self.trace.consume(body):
                    if (
                        not previous_terminal
                        and self.trace.terminal
                        and _RB_END.search(body) is None
                        and not body.partition(":")[0].endswith(
                            (
                                "Error",
                                "Exception",
                                "Warning",
                                "Interrupt",
                                "Exit",
                                "Iteration",
                            )
                        )
                    ):
                        return [*self._flush(False), (item, False)]
                    if not within_limit:
                        return [*self._flush(False), (item, False)]
                    self.pending.append(item)
                    self.chars += len(line)
                    return []
            elif (
                within_limit
                and not body.lstrip().startswith(("{", "["))
                and application_anchor(body) is None
            ):
                combined = "\n".join([*self.bodies, body])
                state = _json_state(combined)
                if state != "invalid":
                    self.pending.append(item)
                    self.bodies.append(body)
                    self.chars += len(line)
                    return self._flush(True) if state == "complete" else []
        output = self.finish()
        if len(line) <= _MAX_CHARS:
            kind = application_anchor(body)
            self.trace = TracebackState.start(kind) if kind is not None else None
            if self.trace is not None or (
                body.startswith("{") and _json_state(body) == "open"
            ):
                self.pending.append(item)
                self.bodies.append(body)
                self.prefix = prefix
                self.chars = len(line)
                return output
        return [*output, (item, False)]


def continuations(lines: Iterable[str]) -> list[bool]:
    scanner = WrappedRecords[str](lambda line: line)
    flags = [flag for line in lines for _, flag in scanner.push(line)]
    flags.extend(flag for _, flag in scanner.finish())
    return flags
