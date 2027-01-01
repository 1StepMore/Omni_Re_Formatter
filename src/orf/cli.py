"""ORF CLI entry point for format conversion."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import click

# Converter imports kept here for backward compat (tests patch orf.cli.MD2DOCXConverter etc.)
# Command modules import from orf.channels.* directly and use lazy imports.
from orf.channels.md2docx import MD2DOCXConverter  # noqa: F401
from orf.channels.md2odt import MD2ODTConverter  # noqa: F401
from orf.channels.md2epub import MD2EPUBConverter  # noqa: F401
from orf.channels.md2html import MD2HTMLConverter  # noqa: F401
from orf.converters.base import BaseConverter  # noqa: F401
from orf.converters.options import ConverterOptions  # noqa: F401
from orf.parsers.manifest import parse_manifest, find_manifest, ManifestParseError  # noqa: F401
from orf.parsers.frontmatter import (  # noqa: F401
    parse_frontmatter,
    FrontmatterParseError,
    has_frontmatter,
)
from orf.error_handlers.conversion_error import FormatDetectionError  # noqa: F401
from orf.logging import setup_logger, get_logger

logger = get_logger("cli")


# Cache and JSON/error helpers live in orf.cli_support (B3 CLI thin/freeze,
# #172). Re-exported here because command modules and tests import them
# from orf.cli.
from orf.cli_support import (  # noqa: F401, E402
    CACHE_DIR_NAME,
    _cache_enabled,
    _cache_key_apply_md,
    _cache_key_apply_xliff,
    _cache_logger,
    _cache_root,
    _check_cache,
    _clear_orf_cache,
    _error_item_to_dict,
    _error_item_to_str,
    _hash_file,
    _pandoc_mode_token,
    _safe_json_dumps,
    _sanitize_for_json,
    _warning_item_to_dict,
    _write_cache,
)

# Set by _maybe_install_fake_pandoc() once the stub is actually installed.
# Deliberately NOT read from the env var: test jobs export
# OMNI_TEST_FAKE_PANDOC=1 process-wide (e2e contract-tests.yml) while calling
# cache helpers directly, never going through main(). Keying the cache off the
# env var alone disabled caching for those tests too (issue #429).
#
# Owned here (with the fake-pandoc seam); orf.cli_support reads it lazily so
# patches to orf.cli._FAKE_PANDOC_ACTIVE still reach the cache helpers.
_FAKE_PANDOC_ACTIVE = False


def _require_output_dir(path: Path, *, output_json: bool = False) -> None:
    """Fail with an actionable message when the output directory is missing (#102).

    A missing output directory used to surface as an unrelated converter
    error (e.g. "Failed to repack DOCX: [Errno 2] No such file or
    directory: '<out>'"), sending agents chasing the XLIFF or the input
    document instead of the directory.

    The directory is deliberately NOT created here: the documented contract
    (validation scenario ``tool-orf-json-failure-exit``) is that a missing
    output directory is a clean failure, not an implicit side effect. Callers
    pass the *parent* of a file output (apply-md / apply-xliff) or the output
    directory itself (convert-batch).
    """
    if path.is_dir():
        return
    message = (
        f"Output directory does not exist: {path} — create it first "
        f"(mkdir -p {path})"
    )
    if output_json:
        from orf.errors_contract import error_contract_fields

        click.echo(
            _safe_json_dumps(
                {
                    "success": False,
                    "output_path": None,
                    "errors": [
                        {
                            "code": "OUTPUT_DIR_MISSING",
                            "message": message,
                            "recovery_strategy": None,
                            **error_contract_fields("OUTPUT_DIR_MISSING"),
                        }
                    ],
                    "warnings": [],
                    "metadata": {},
                }
            )
        )
        raise SystemExit(1)
    raise click.ClickException(message)


def _json_requested(args: list[str]) -> bool:
    """True when ``--json`` is an option, not a positional after ``--``."""
    if "--" in args:
        return "--json" in args[: args.index("--")]
    return "--json" in args


def _usage_error_hint(exc: click.ClickException) -> str:
    """Actionable next step for a parameter-layer error.

    The hint is derived from click's own parameter metadata (Choice values,
    Path(exists=True), ...) so it cannot drift from the parser that rejected
    the input.
    """
    param = getattr(exc, "param", None)
    param_type = getattr(param, "type", None)
    if isinstance(param_type, click.Choice):
        return "合法取值为: " + ", ".join(str(c) for c in param_type.choices)
    if isinstance(param_type, click.Path) and param_type.exists:
        return "检查路径是否存在；相对路径以当前目录为基准"
    if isinstance(exc, click.NoSuchCommand):
        return "命令不存在；运行 orf --help 查看可用命令"
    if isinstance(exc, click.NoSuchOption):
        return "运行 orf <command> --help 查看可用选项"
    if isinstance(exc, click.MissingParameter):
        return "补上必填参数，或运行 orf <command> --help 查看用法"
    return "运行 orf <command> --help 查看用法"


def _emit_usage_error_json(exc: click.ClickException) -> None:
    """Write the §R3 failure envelope for a usage error to stdout (ORF#156).

    The original click message is kept on stderr as well: agents parse the
    stdout envelope, while humans and the existing scenarios read click's
    wording from stderr.
    """
    from orf.errors_contract import error_contract_fields

    click.echo(exc.format_message(), err=True)
    click.echo(
        _safe_json_dumps(
            {
                "success": False,
                "errors": [
                    {
                        "code": "USAGE_ERROR",
                        "message": exc.format_message(),
                        "hint": _usage_error_hint(exc),
                        **error_contract_fields("USAGE_ERROR"),
                    }
                ],
            }
        )
    )


class _OrfGroup(click.Group):
    """Keep click's rc=2 for usage errors, but add the JSON envelope under --json.

    Click parses arguments/options before the command body runs, so a missing
    input path or an invalid Choice value never reaches the commands' own
    ``--json`` handling: the caller got rc=2 with an empty stdout and could
    not tell "file missing" from "format typo" from "conflicting options"
    (ORF#156). Without ``--json`` the invocation is delegated unchanged, so
    click's default output is untouched.
    """

    def main(
        self,
        args: Any = None,
        prog_name: Any = None,
        complete_var: Any = None,
        standalone_mode: bool = True,
        windows_expand_args: bool = True,
        **extra: Any,
    ) -> Any:
        if args is None:
            args = sys.argv[1:]
        args = list(args)
        if not standalone_mode or not _json_requested(args):
            try:
                return super().main(
                    args=args,
                    prog_name=prog_name,
                    complete_var=complete_var,
                    standalone_mode=False,
                    windows_expand_args=windows_expand_args,
                    **extra,
                )
            except click.UsageError as exc:
                exc.show()
                click.echo(f"提示: {_usage_error_hint(exc)}", err=True)
                raise SystemExit(exc.exit_code) from None
            except click.ClickException as exc:
                exc.show()
                raise SystemExit(exc.exit_code) from None
            except click.Abort:
                click.echo("Aborted!", err=True)
                raise SystemExit(1) from None
        try:
            return super().main(
                args=args,
                prog_name=prog_name,
                complete_var=complete_var,
                standalone_mode=False,
                windows_expand_args=windows_expand_args,
                **extra,
            )
        except click.ClickException as exc:
            _emit_usage_error_json(exc)
            raise SystemExit(exc.exit_code) from None
        except click.Abort:
            click.echo("Aborted!", err=True)
            raise SystemExit(1) from None


@click.group(cls=_OrfGroup)
@click.version_option(package_name="omni-re-formatter", prog_name="orf")
@click.option("--verbose", "-v", is_flag=True, help="启用详细日志")
@click.option(
    "--log-format",
    type=click.Choice(["console", "json"]),
    default=None,
    envvar="OMNI_LOG_FORMAT",
    help="日志输出格式: 'console' (默认) 或 'json'。也可通过 OMNI_LOG_FORMAT 环境变量设置。",
)
@click.option("--load-dotenv", is_flag=True, default=False, help="Load .env file before running (opt-in)")
@click.pass_context
def main(ctx: click.Context, verbose: bool, log_format: str | None = None, load_dotenv: bool = False) -> None:
    """ORF - Omni-Re-Formatter: 将本地化后的 MD/XLIFF 还原为目标复杂格式。"""
    if load_dotenv or os.environ.get("ORF_AUTOLOAD_DOTENV") == "1":
        _load_env_for_orf()
    log_level = "DEBUG" if verbose else "INFO"
    if log_format:
        os.environ["OMNI_LOG_FORMAT"] = log_format
    setup_logger(level=log_level)
    _maybe_install_fake_pandoc()
    # The cache gate is process-global state, so it must not outlive this
    # invocation: a test suite that invokes the CLI once and then exercises
    # the cache helpers directly (test_orf_cache.py) would otherwise inherit
    # FAKE_PANDOC_ACTIVE and see every cache write silently skipped.
    ctx.call_on_close(_reset_fake_pandoc_active)


def _reset_fake_pandoc_active() -> None:
    """Clear the cache gate once the CLI invocation ends (see main())."""
    global _FAKE_PANDOC_ACTIVE
    _FAKE_PANDOC_ACTIVE = False


def _maybe_install_fake_pandoc() -> None:
    """Monkey-patch subprocess.run for OMNI_TEST_FAKE_PANDOC=1."""
    if os.environ.get("OMNI_TEST_FAKE_PANDOC") != "1":
        return
    import subprocess as _subprocess
    from pathlib import Path as _SeamPath

    _suite_root = _SeamPath(__file__).resolve().parents[3]
    if str(_suite_root) not in sys.path:
        sys.path.insert(0, str(_suite_root))
    try:
        from tests.test_e2e_pipeline_fixtures import _FakePandocRunner
    except ImportError:
        return

    global _FAKE_PANDOC_ACTIVE
    _fake_runner = _FakePandocRunner()
    _original_run = _subprocess.run

    def _patched_run(*args, **kwargs):
        try:
            cmd = args[0] if args else kwargs.get("args") or kwargs.get("cmd")
        except (IndexError, KeyError, TypeError):
            logger.exception("Failed to extract command from patched subprocess call")
            cmd = None
        if cmd and isinstance(cmd, (list, tuple)) and len(cmd) > 0 and "pandoc" in str(cmd[0]):
            return _fake_runner(*args, **kwargs)
        return _original_run(*args, **kwargs)

    _subprocess.run = _patched_run
    _FAKE_PANDOC_ACTIVE = True


def _load_dotenv_for_orf(env_path: Path) -> None:
    """Parse and export .env file without blocking on missing keys."""
    try:
        content = env_path.read_text()
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            # Strip optional 'export' prefix (common shell convention)
            line = line.removeprefix("export ").lstrip()
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value:
                os.environ.setdefault(key, value)
    except Exception as exc:
        logger.warning("Failed to load .env file %s: %s", env_path, exc)


def _load_env_for_orf() -> None:
    """Load .env file for CLI commands.

    Search order:
      1. $ORF_DOTENV env var (explicit override)
      2. ./.env (current working directory)
      3. Walk up parent directories looking for .env
      4. ~/.config/orf/.env (user-level fallback)

    If no .env is found, the function returns silently.
    """
    from pathlib import Path as _Path

    search_paths: list[_Path] = []
    explicit = os.environ.get("ORF_DOTENV")
    if explicit:
        search_paths.append(_Path(explicit))
    search_paths.append(_Path.cwd() / ".env")
    for parent in _Path.cwd().resolve().parents:
        candidate = parent / ".env"
        if candidate not in search_paths:
            search_paths.append(candidate)
    search_paths.append(_Path.home() / ".config" / "orf" / ".env")

    for env_path in search_paths:
        if env_path.exists() and env_path.is_file():
            _load_dotenv_for_orf(env_path)
            return


# ========== Register commands ==========


@click.command("version")
def version() -> None:
    """Print the ORF version (same output as --version)."""
    from orf import __version__

    click.echo(f"orf, version {__version__}")


from orf.commands.apply_md import apply_md  # noqa: E402
from orf.commands.apply_xliff import apply_xliff  # noqa: E402
from orf.commands.convert_batch import convert_batch  # noqa: E402
from orf.commands.info import info  # noqa: E402
from orf.commands.capabilities import capabilities  # noqa: E402
from orf.commands.detect_format import detect_format  # noqa: E402
from orf.commands.doctor import doctor  # noqa: E402

main.add_command(apply_md)
main.add_command(apply_xliff)
main.add_command(convert_batch)
main.add_command(capabilities)
main.add_command(detect_format)
main.add_command(info)
main.add_command(doctor)
main.add_command(version)

if __name__ == "__main__":
    main()
