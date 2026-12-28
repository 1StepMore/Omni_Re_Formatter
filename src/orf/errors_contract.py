"""§1.6 error contract table: fix_hint + retryable per ORF error code.

Single source of truth for the additive contract fields attached to every
error object emitted by the CLI and MCP surfaces. Existing error fields
(code, message, recovery_strategy) are never modified or removed.
"""

from __future__ import annotations

from typing import Any

_DEFAULT_FIX_HINT = (
    "Inspect the error message and server logs, fix the input or environment, "
    "then retry."
)

FIX_HINTS: dict[str, str] = {
    # CLI / shared
    "OUTPUT_DIR_MISSING": (
        "Create the output directory first (mkdir -p <dir>) or pass an existing parent directory."
    ),
    "USAGE_ERROR": (
        "Check the command usage with 'orf <command> --help', fix the arguments, then rerun."
    ),
    "OUTPUT_MISSING": (
        "Check the converter logs and confirm the input produced an artifact; verify Pandoc/dependencies."
    ),
    "OUTPUT_NOT_WRITABLE": (
        "Choose a writable --output file path (not a directory) and check free disk space."
    ),
    "CONVERSION_ERROR": (
        "Inspect the message for the failing converter, validate the input file, then retry."
    ),
    "INTERNAL_ERROR": (
        "Rerun with --verbose for logs and report the traceback if the failure persists."
    ),
    "UNKNOWN": (
        "Inspect the error message, check the input and environment, then retry."
    ),
    "JSON_BACKFILL_ERROR": (
        "Validate the XLIFF and skeleton JSON structure, then rerun the backfill."
    ),
    "MISSING_DEPENDENCY": (
        "Install the missing dependency (for example Pandoc) and retry."
    ),
    "PANDOC_FAILED": (
        "Check Pandoc's stderr in the message, fix the input or arguments, then retry."
    ),
    "PANDOC_NOT_FOUND": (
        "Install Pandoc and ensure it is on PATH, then retry."
    ),
    "PANDOC_TIMEOUT": (
        "Retry with a smaller document or raise the conversion timeout."
    ),
    "PANDOC_ERROR": (
        "Check Pandoc's output in the message, fix the input, then retry."
    ),
    # XLIFF backfill channels
    "XLIFF_NOT_FOUND": (
        "Verify the XLIFF path exists and points to the translated file, then retry."
    ),
    "XLIFF_PARSE_ERROR": (
        "Validate the XLIFF XML structure/schema, then retry."
    ),
    "EML_SKELETON_ERROR": (
        "Verify the EML skeleton is a valid message.eml archive, then retry."
    ),
    "EML_MAP_MISMATCH": (
        "Regenerate the XLIFF/eml_map.json sidecar from the same skeleton, then retry."
    ),
    "EML_BODY_DECODE_ERROR": (
        "Check the EML body charset/encoding or regenerate the skeleton, then retry."
    ),
    "EML_UNIT_MISMATCH": (
        "Regenerate the XLIFF from the same EML skeleton so unit IDs match, then retry."
    ),
    "EML_SERIALIZE_ERROR": (
        "Inspect the message for the failing MIME part, fix the input, then retry."
    ),
    "EML_UNSUPPORTED_CTE": (
        "Use a skeleton whose body part has a supported content-transfer-encoding, then retry."
    ),
    "EML_BOUNDARY_CHANGED": (
        "Re-run with a source skeleton whose MIME boundary is not rewritten."
    ),
    "EML_WRITE_ERROR": (
        "Check the output path permissions and free disk space, then retry."
    ),
    "XLSX_SKELETON_ERROR": (
        "Verify the XLSX skeleton archive is valid and readable, then retry."
    ),
    "XLSX_WORKBOOK_ERROR": (
        "Verify the skeleton workbook is a valid .xlsx file, then retry."
    ),
    "XLSX_MAP_MISMATCH": (
        "Regenerate xliff_map.json and the XLIFF from the same skeleton, then retry."
    ),
    "XLSX_WRITE_ERROR": (
        "Check the output path permissions and free disk space, then retry."
    ),
    "SIDECAR_VERSION_FALLBACK": (
        "No action required; review the sidecar version mismatch warning if precision matters."
    ),
    "HEADERS_REBUILT": (
        "No action required; verify rebuilt headers if header metadata matters."
    ),
    "UNITS_UNTRANSLATED": (
        "Check that every XLIFF unit has a target translation, then retry if needed."
    ),
    "ROWS_UNTRANSLATED": (
        "Check that every mapped workbook row has a translation, then retry if needed."
    ),
    "WARNING": (
        "Review the warning message and adjust the input if it affects the output."
    ),
    # MCP surface
    "AUTH_FAILED": (
        "Re-issue the call with the correct auth_token matching MCP_SHARED_SECRET."
    ),
    "RATE_LIMITED": (
        "Wait for the rate-limit window to reset, then retry with lower concurrency."
    ),
    "ORF_ERROR": (
        "Inspect the server logs; if the error persists, file a bug report."
    ),
    "ORF_UNKNOWN_TOOL": (
        "Call one of the advertised ORF tools and check the tool name spelling."
    ),
    "ORF_INTERNAL_ERROR": (
        "Inspect the server logs for the traceback; avoid blind retries and file a bug if it persists."
    ),
    "EMPTY_OUTPUT": (
        "Check the CLI installation and server logs, then retry or file a bug report."
    ),
    "JSON_PARSE_ERROR": (
        "Check the CLI stdout and server logs for invalid JSON, then file a bug report."
    ),
    "CLI_ERROR": (
        "Inspect the CLI stderr in the message, fix the cause, then retry if transient."
    ),
    "CLI_TIMEOUT": (
        "Retry with a smaller document or raise ORF_MCP_TIMEOUT."
    ),
    "MCP_TOOL_TIMEOUT": (
        "Retry with a smaller document or raise MCP_TOOL_TIMEOUT."
    ),
    "MISSING_INPUT": (
        "Provide either input_md (path) or content (inline markdown), then re-issue."
    ),
    "MUTUALLY_EXCLUSIVE": (
        "Remove one of the mutually exclusive parameters, then re-issue."
    ),
    "INLINE_CONTENT_WRITE_FAILED": (
        "Check temp directory disk space and write permissions, then retry."
    ),
    "INLINE_REFERENCE_DOC_WRITE_FAILED": (
        "Check temp directory disk space and write permissions, then retry."
    ),
    "PATH_NOT_ALLOWED": (
        "Use a path inside ORF_MCP_ALLOWED_DIRS, then re-issue."
    ),
    "FILE_PATH_NOT_ALLOWED": (
        "Pass data_base64 instead of file_path for images, then re-issue."
    ),
}

RETRYABLE: dict[str, bool] = {
    "OUTPUT_DIR_MISSING": False,
    "USAGE_ERROR": False,
    "OUTPUT_MISSING": False,
    "OUTPUT_NOT_WRITABLE": False,
    "CONVERSION_ERROR": False,
    "INTERNAL_ERROR": True,
    "UNKNOWN": False,
    "JSON_BACKFILL_ERROR": False,
    "MISSING_DEPENDENCY": True,
    "PANDOC_FAILED": True,
    "PANDOC_NOT_FOUND": False,
    "PANDOC_TIMEOUT": True,
    "PANDOC_ERROR": True,
    "XLIFF_NOT_FOUND": False,
    "XLIFF_PARSE_ERROR": False,
    "EML_SKELETON_ERROR": False,
    "EML_MAP_MISMATCH": False,
    "EML_BODY_DECODE_ERROR": False,
    "EML_UNIT_MISMATCH": False,
    "EML_SERIALIZE_ERROR": False,
    "EML_UNSUPPORTED_CTE": False,
    "EML_BOUNDARY_CHANGED": False,
    "EML_WRITE_ERROR": False,
    "XLSX_SKELETON_ERROR": False,
    "XLSX_WORKBOOK_ERROR": False,
    "XLSX_MAP_MISMATCH": False,
    "XLSX_WRITE_ERROR": False,
    "SIDECAR_VERSION_FALLBACK": False,
    "HEADERS_REBUILT": False,
    "UNITS_UNTRANSLATED": False,
    "ROWS_UNTRANSLATED": False,
    "WARNING": False,
    "AUTH_FAILED": False,
    "RATE_LIMITED": True,
    "ORF_ERROR": True,
    "ORF_UNKNOWN_TOOL": False,
    "ORF_INTERNAL_ERROR": False,
    "EMPTY_OUTPUT": True,
    "JSON_PARSE_ERROR": True,
    "CLI_ERROR": True,
    "CLI_TIMEOUT": True,
    "MCP_TOOL_TIMEOUT": True,
    "MISSING_INPUT": False,
    "MUTUALLY_EXCLUSIVE": False,
    "INLINE_CONTENT_WRITE_FAILED": True,
    "INLINE_REFERENCE_DOC_WRITE_FAILED": True,
    "PATH_NOT_ALLOWED": False,
    "FILE_PATH_NOT_ALLOWED": False,
}


def fix_hint_for(code: str) -> tuple[str, bool]:
    """Return ``(fix_hint, retryable)`` for *code*; unknown codes get a safe fallback."""
    hint = FIX_HINTS.get(code)
    if not hint:
        hint = _DEFAULT_FIX_HINT
    retryable = RETRYABLE.get(code, False)
    return hint, retryable


def error_contract_fields(code: str) -> dict[str, Any]:
    """Return the additive §1.6 fields as a dict ready to splat into an error object."""
    hint, retryable = fix_hint_for(code)
    return {"fix_hint": hint, "retryable": retryable}


__all__ = [
    "FIX_HINTS",
    "RETRYABLE",
    "fix_hint_for",
    "error_contract_fields",
]
