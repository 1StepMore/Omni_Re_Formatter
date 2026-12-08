"""ORF 日志系统 — 基于 structlog 的结构化 JSON 日志。

匹配 OPP/OL 的日志惯例：标准 JSON 字段（timestamp、level、module、
request_id、event）+ env var ``OMNI_LOG_FORMAT=json`` 切换。

structlog 是惰性导入的：导入本模块、以及 ``get_logger()``（各业务模块在
导入期调用）都不应把整套日志渲染栈拖进 CLI 的启动路径。第一次真正写
日志、或显式调用 ``setup_logger()`` 之后才配置 structlog。
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # mypy 需要这个静态可见的名字；运行时靠 _get_structlog() 惰性导入
    import structlog  # noqa: F401

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True, parents=True)

LOG_FILE_PATTERN = "orf_{date}.log"
MAX_BYTES = 10 * 1024 * 1024
BACKUP_COUNT = 5

_loggers: dict[str, Any] = {}

_structlog: Any = None


def _get_structlog():
    """首次调用时才 import —— CLI 的 ``--help`` 不该付这个钱。"""
    global _structlog
    if _structlog is None:
        import structlog

        _structlog = structlog
    return _structlog


def _uppercase_level(_logger: Any, _method_name: str, event_dict: dict) -> dict:
    if "level" in event_dict:
        event_dict["level"] = event_dict["level"].upper()
    return event_dict


def _add_module_field(_logger: Any, _method_name: str, event_dict: dict) -> dict:
    name = event_dict.pop("logger", None)
    if name is not None and "module" not in event_dict:
        event_dict["module"] = name
    return event_dict


def _is_json_mode() -> bool:
    return os.environ.get("OMNI_LOG_FORMAT", "console").lower() == "json"


def _build_processors() -> list:
    """Pre-processors used by both structlog and the ProcessorFormatter."""
    structlog = _get_structlog()
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.ExtraAdder(),
        structlog.stdlib.add_logger_name,
        _add_module_field,
        structlog.stdlib.add_log_level,
        _uppercase_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]


def _build_final_renderer() -> Any:
    """Return the final renderer (JSON in json mode, ConsoleRenderer otherwise)."""
    structlog = _get_structlog()
    if _is_json_mode():
        return structlog.processors.JSONRenderer(sort_keys=True)
    return structlog.dev.ConsoleRenderer(colors=False)


def _build_formatter(json_mode: bool) -> logging.Formatter:
    """Back-compat shim: returns a stdlib formatter for legacy stdlib-only tests.

    New code should use the structlog primary path via ``setup_logger()``
    which wires the ``ProcessorFormatter`` onto the file handler.
    """
    if json_mode:
        from pythonjsonlogger.json import JsonFormatter
        return JsonFormatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
            rename_fields={
                "asctime": "timestamp",
                "levelname": "level",
                "name": "module",
            },
        )
    return logging.Formatter(
        '[%(asctime)s.%(msecs)03d] [%(levelname)s] [%(name)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
    )


def _get_stdlib_handler_formatter(json_mode: bool) -> logging.Formatter:
    """Return a ProcessorFormatter that produces the same JSON/text as structlog."""
    if not json_mode:
        return logging.Formatter(
            '[%(asctime)s.%(msecs)03d] [%(levelname)s] [%(name)s] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S',
        )
    structlog = _get_structlog()
    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=_build_processors(),
        processor=_build_final_renderer(),
    )


def _build_logger_factory(file: Any = None):
    """Build the named PrintLogger factory (requires structlog)."""
    structlog = _get_structlog()

    # structlog 的 stub 里没有暴露 PrintLogger，但运行时确实有 —— 基类必须是运行时值，
    # 所以这里显式忽略 name-defined；功能由 tests/test_lazy_logging.py 覆盖。
    class _NamedPrintLogger(structlog.PrintLogger):  # type: ignore[name-defined]
        def __init__(self, file=None) -> None:
            super().__init__(file)
            self.name = "unnamed"

    class _NamedPrintLoggerFactory:
        """Print logger factory that stores the logger name so ``add_logger_name`` works."""

        def __init__(self, file=None) -> None:
            self.file = file

        def __call__(self, *args: Any) -> _NamedPrintLogger:
            logger = _NamedPrintLogger(self.file)
            if args:
                first = args[0]
                if isinstance(first, str):
                    logger.name = first
                else:
                    logger.name = getattr(first, "name", "unnamed")
            return logger

    return _NamedPrintLoggerFactory(file=file)


class _LazyFormatter(logging.Formatter):
    """Defer structlog-backed formatter construction until the first record.

    ``get_logger()`` runs at import time in dozens of modules; building the
    structlog processors there is what made ``import orf.cli`` expensive.
    The first record that actually needs formatting pays the cost instead.
    """

    def __init__(self, json_mode: bool, level: int, *, console: bool = False) -> None:
        super().__init__()
        self._json_mode = json_mode
        self._level = level
        self._console = console
        self._inner: logging.Formatter | None = None

    def format(self, record: logging.LogRecord) -> str:
        if self._inner is None:
            _ensure_structlog_configured(self._level, file=sys.stderr)
            if self._console and not self._json_mode:
                self._inner = logging.Formatter('[%(levelname)s] %(message)s')
            else:
                self._inner = _get_stdlib_handler_formatter(self._json_mode)
        return self._inner.format(record)


def _ensure_structlog_configured(level: int, file: Any = None) -> None:
    structlog = _get_structlog()
    structlog.configure(
        processors=_build_processors() + [_build_final_renderer()],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=_build_logger_factory(file=file),
        cache_logger_on_first_use=True,
    )


def setup_logger(name: str = "orf", level: str = "INFO") -> logging.Logger:
    if name in _loggers:
        return _loggers[name]

    level = os.environ.get("ORF_LOG_LEVEL", level).upper()

    json_mode = _is_json_mode()
    numeric_level = getattr(logging, level, logging.INFO)

    logger = logging.getLogger(name)
    logger.setLevel(numeric_level)

    if not logger.handlers:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(numeric_level)
        console_handler.setFormatter(
            _LazyFormatter(json_mode, numeric_level, console=True)
        )
        logger.addHandler(console_handler)

        log_file = LOG_DIR / LOG_FILE_PATTERN.format(date=datetime.now().strftime("%Y%m%d"))
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=MAX_BYTES,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(_LazyFormatter(json_mode, numeric_level))
        logger.addHandler(file_handler)

    _loggers[name] = logger
    return logger


def get_audit_logger(name: str = "orf.audit") -> logging.Logger:
    """Get audit logger with correlation_id, agent_id, request_id fields.

    Backed by structlog: the audit log emits the same JSON shape as the
    main logger, with audit-specific fields bound via the structlog
    contextvars (``correlation_id``, ``agent_id``, ``request_id``).
    """
    logger = logging.getLogger(name)
    if name not in _loggers:
        audit_file = LOG_DIR / f"audit_{datetime.now().strftime('%Y%m%d')}.log"
        handler = RotatingFileHandler(
            audit_file, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8",
        )
        handler.setLevel(logging.INFO)
        handler.setFormatter(_LazyFormatter(_is_json_mode(), logging.INFO))
        logger.addHandler(handler)
        _loggers[name] = logger
    return logger


def log_request_id(request_id: str, context: str = "") -> None:
    """Log a request_id entry to the audit log (B2).

    Writes a single audit line with the request_id and optional
    context message. Used by ORF entry points to trace a
    request from OPP -> OL -> ORF.
    """
    logger = get_audit_logger()
    if context:
        logger.info(f"request_id={request_id} {context}", extra={"request_id": request_id})
    else:
        logger.info(f"request_id={request_id}", extra={"request_id": request_id})


def get_logger(name: str = "orf") -> logging.Logger:
    """Get a stdlib logger for the given module path (back-compat API)."""
    if name in _loggers:
        return _loggers[name]
    return setup_logger(name)


def bind_request_id(request_id: str) -> None:
    """Bind a request_id to the current context (auto-emitted in JSON output)."""
    _get_structlog().contextvars.bind_contextvars(request_id=request_id)


def clear_request_id() -> None:
    """Clear the bound request_id from the current context."""
    _get_structlog().contextvars.unbind_contextvars("request_id")
