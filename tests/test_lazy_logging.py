"""日志模块惰性化回归锁：CLI import 不应拖进 structlog。

必须用子进程 —— 同进程里 pytest 及其插件可能已经 import 过 structlog。
"""
from __future__ import annotations

import subprocess
import sys


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
    )


def test_cli_import_does_not_load_structlog():
    out = _run(
        "import orf.cli,sys;"
        "print('structlog' in sys.modules)"
    )
    assert out.stdout.strip() == "False", "structlog eagerly imported at CLI import"


def test_get_logger_does_not_load_structlog():
    out = _run(
        "from orf.logging import get_logger;"
        "import sys;"
        "get_logger('lazy-check');"
        "print('structlog' in sys.modules)"
    )
    assert out.stdout.strip() == "False", "structlog eagerly imported by get_logger()"


def test_first_log_record_configures_structlog():
    """惰性化不是“永久不配置”：第一条日志到达时必须完成 structlog 配置。"""
    out = _run(
        "import orf.logging as L, sys;"
        "assert 'structlog' not in sys.modules;"
        "log = L.get_logger('lazy-first-record');"
        "assert 'structlog' not in sys.modules;"
        "log.info('lazy logging works');"
        "print('structlog' in sys.modules)"
    )
    assert out.stdout.strip() == "True", "first log record did not configure structlog"


def test_logger_still_works():
    from orf.logging import get_logger

    log = get_logger("test")
    log.info("lazy logging works")  # 不抛异常即可
