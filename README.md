# Omni-Re-Formatter (ORF)

ORF is the final step in the Omni document localization ecosystem, responsible for converting standardized intermediate representations back into complex target formats.

[![Test status](https://github.com/1StepMore/Omni_Re_Formatter/actions/workflows/test.yml/badge.svg)](https://github.com/1StepMore/Omni_Re_Formatter/actions/workflows/test.yml)

## Core Features

- Reads OL-translated MD/XLIFF, manifest.json, and skeleton.zip
- Leverages mature tools like Pandoc, md2pptx, and translate-toolkit
- Combines with custom glue code (manifest parsing, skeleton backfill, resource path resolution)
- Reassembles and generates localized complex-format documents
- **Native AI Agent integration**: exposed as AI Agent Tools via MCP Server, supporting Foreman/Specialist intelligent orchestration

### Test status

[![Test status](https://github.com/1StepMore/Omni_Re_Formatter/actions/workflows/test.yml/badge.svg)](https://github.com/1StepMore/Omni_Re_Formatter/actions/workflows/test.yml)

CI runs on the upstream [1StepMore](https://github.com/1StepMore) repo and is
currently green, driven by `.github/workflows/test.yml` (tests) and
`.github/workflows/release.yml` (release). The `renanzai40` backup mirrors still
do not run GitHub Actions, so this badge reflects the upstream repo only.

Run the tests locally (from this repo):

```bash
pytest tests/ -q          # full in-repo suite
```

For the suite-level validation entry point (per-repo tier-1 scenario library)
and full per-repo verification guidance, see `AGENTS.md` → "How to validate
this module".

## Supported Formats

### MD Backfill
- DOCX, ODT, EPUB, HTML, RTF, PDF, PPTX
- ICML (InDesign), SRT (subtitles)

### XLIFF Backfill
- DOCX, PPTX, EPUB, HTML, ODT, PDF, JSON, XLSX, EML

### Cloud Storage
- AWS S3, Azure Blob Storage

### AI Assistance
- Layout overflow detection and correction

### Data Formats
- XLSX, CSV, JSON

### Structured Markup
- XML

### Jupyter Notebooks
- IPYNB

### Email Formats
- EML, MSG

### Conversion Engine Dependencies

- **pandoc path**: MD→{DOCX, ODT, EPUB, RTF, ICML} requires `pandoc` (provided automatically by `pypandoc-binary` when `pip install omni-re-formatter` is run).
- **Pure Python path**: MD→HTML and MD→PDF (weasyprint engine) do not depend on pandoc; they use the `markdown` library + WeasyPrint.
- **MD→PPTX**: uses the `md2pptx` CLI ([MartinPacker/md2pptx](https://github.com/MartinPacker/md2pptx)) — a **Python 3 script**, not a pip package and not a prebuilt release binary. Clone the repo and `chmod +x md2pptx`; keep the directory beside its helper modules (`funnel.py`, `paragraph.py`, …). Requires Python 3 + `python-pptx>=1.0` (`pip install 'python-pptx>=1.0'`); inline math additionally needs `latex2mathml` + `lxml`. ORF runs it as `md2pptx INPUT.md OUTPUT.pptx` and falls back to pandoc when it is missing.
- **XLIFF cross-format**: not supported. `apply-xliff` is format-preserving; a cross-format request (e.g. DOCX XLIFF -> PPTX) fails with a "not implemented" error. `--force` is still accepted but inert. Use `apply-md` for cross-format output.
- **Email format**: MD→MSG auto-generates default headers when `email_headers` frontmatter is missing, no longer hard-failing.
- **MD→MSG format**: requires `aspose-email-foss` (GPLv3 open-source fork) — `pip install 'omni-re-formatter[email-output]'`.
  Aspose is a commercial library. **We recommend using .eml format** (fully supported by ORF with graceful fallback via W2.1), an open standard.

## Platform support

**Tested: Windows 11 and Linux (Ubuntu 24.04, x86_64).** Every release check runs
the full lifecycle on both — install → CLI → a real artifact → the test suite.

**macOS: not tested.** We have no macOS machine, so nothing here has been verified
on it. It is likely close to Linux (POSIX userland, system tzdata, no `chcp`), but
the differences below are unmeasured — treat any macOS run as **unverified** and
please open an issue with `uname -a` + the command + the output:

| area | macOS vs Linux |
|:--|:--|
| userland | BSD `sed -i ''`, `awk`, `date -r` differ from GNU |
| `timeout` | not shipped; needs `brew install coreutils` (then `gtimeout`) |
| filesystem | APFS default is **case-insensitive** (Linux is case-sensitive) |
| process model | `multiprocessing` defaults to `spawn` (Linux uses `fork`) |
| python | usually Homebrew's `/opt/homebrew/bin/python3`; `/usr/bin/python3` is a stub |
| accelerators | Apple Silicon has no CUDA (torch uses MPS; some steps are CPU-only) |

## Installation

```bash
# Core functionality
pip install omni-re-formatter

# Development dependencies
pip install -e ".[dev]"

# Optional dependencies
pip install -e ".[weasyprint]"   # PDF generation
pip install -e ".[cloud]"       # S3/Azure support
pip install -e ".[ai]"          # AI layout correction
pip install -e ".[office]"      # XLSX support
pip install -e ".[notebook]"    # IPYNB support
pip install -e ".[email-output]" # MSG support
pip install -e ".[mcp]"         # MCP Server (AI Agent integration)

> **System dependencies required for `[weasyprint]`**: WeasyPrint needs C
> libraries for PDF rendering. Without them, the import succeeds but PDF
> generation crashes at runtime.
> 
> ```bash
> # Debian / Ubuntu:
> sudo apt-get install -y libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0 \
>   libcairo2 libcairo-gobject2 libgdk-pixbuf2.0-0 shared-mime-info
> # macOS (Homebrew):
> brew install pango cairo gdk-pixbuf
> ```
> 
> See [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) for the Docker
> setup and other platform-specific notes.
```

## Quick Start

### MD frontmatter

An MD file can start with a YAML frontmatter block. ORF reads it for language
and provenance metadata:

```yaml
---
source_lang: en                        # required
target_lang: zh                        # required
original_file: manual.docx             # optional
processor: "OL"                        # optional
version: "0.2.6"                       # optional
translated_at: 2026-06-04T20:00:00Z     # optional
request_id: req-123                    # optional
---
```

`source_lang` and `target_lang` are the only required fields. A missing
frontmatter block, or a missing required field, is reported as a **WARNING**
(not an error) and the conversion still runs.

### CLI Usage

```bash
# MD to DOCX
orf apply-md translated.md --target-format docx --output result.docx

# MD to EPUB — JSON output
orf apply-md translated.md --target-format epub --output result.epub --json

# XLIFF backfill (requires skeleton.zip)
orf apply-xliff original.docx --xliff translated.xlf --output result.docx

# XLIFF backfill + image injection (from OPP images.json)
orf apply-xliff original.docx --xliff translated.xlf --output result.docx --images-json images.json

# Batch conversion — JSON output
orf convert-batch ./translated --target-format docx --pattern "*.md" --json
```

### Output files and image sidecars

`--output` is a **file path**, not a directory. For MD → DOCX with image
separation enabled (the default), ORF writes the sidecars next to that file,
i.e. in the directory containing `--output`:

| File | Contents |
|------|----------|
| `result.docx` | the converted document |
| `images/` | extracted images (`OLIMG_*`) |
| `images.zip` | the same images packed into one archive |
| `images.json` | image manifest (filename, MIME type, paragraph index, size, hash) |
| `<input-stem>.stripped.md` | the MD with image references removed, used as the pandoc input |

When the input contains no images, ORF writes no empty image sidecars
(`images/`, `images.zip`, `images.json`); a `<input-stem>.stripped.md` is only
produced when there was an image reference to strip. Use
`--no-separate-images` to embed images in the DOCX instead.

**`logs/` is always created in the working directory** (not next to
`--output`): every run appends `logs/audit_<date>.log`. It is a run log, not a
deliverable, and there is currently no flag to disable it — delete it or ignore
it in your packer. An unexpected `logs/` next to your artifacts is expected
behaviour, not a stray file.

**XLIFF backfill without sidecars.** `orf apply-xliff original.docx -x
translated.xlf -o out.docx` works on a document that has **no** `images.json`
(verified: a 2-paragraph docx produced by `apply-md` backfills both targets with
`rc=0`). `--images-json` is only needed when the translated XLIFF carries image
placement data.

### What you see when a conversion fails

| Situation | What you get | What to do |
|:--|:--|:--|
| Unsupported input format (e.g. `.txt` renamed to `.docx`) | non-zero exit + a one-line error naming the file | convert to a supported format first (`capabilities` lists them) |
| Missing glyphs / CJK fallback | document converts, text renders as boxes in the viewer | install the fonts on the machine that renders, or embed fonts in the DOCX |
| Unwritable output path | non-zero exit + the OS error for that path | pick a writable `--output`, keep it a file path (not a directory) |

### MCP Server (AI Agent Integration)

```bash
# Start the MCP Server
orf-mcp-server

# AI Agents can call the following tools via the MCP protocol:
# - apply_md       Convert MD to target format
# - apply_xliff    Apply XLIFF translation to original document (with optional image injection)
# - batch_convert  Batch convert MD files
# - detect_format  Auto-detect document format
# - info           Get document information
# - ping           Health check (returns version)
```

All MCP tools use **Pydantic type models** for input/output validation, preventing call failures due to schema mismatches (measured to reduce such errors from 38% to 0%).

## CLI Commands

| Command | Description | JSON Output |
|---------|-------------|-------------|
| `apply-md` | Convert MD file to target format | `--json` supported |
| `apply-xliff` | Apply XLIFF translation to original document | `--json` supported |
| `convert-batch` | Batch convert MD files | `--json` supported |
| `info` | Show document information | `--json` supported |

## AI Agent-Native Architecture

ORF v0.3.0 was refactored into an **Agent-Oriented** architecture, designed specifically for AI Agent integration rather than as a traditional CLI tool.

### MCP Server — Built for AI Agents

ORF's MCP Server is built on the standard `mcp` server library (the earlier third-party MCP dependency was removed), exposing 7 tools that AI Agents (Claude, Cursor, OpenCode, etc.) can call directly via the standard MCP protocol to leverage ORF's document conversion capabilities.

```
AI Agent (Claude/Cursor) 
    │
    ▼ MCP protocol
┌──────────────────┐
│  ORF MCP Server   │
│  ┌──────────────┐ │
│  │ apply_md     │ │  ← Pydantic type validation
│  │ apply_xliff  │ │  ← Path security check
│  │ batch_convert│ │  ← Subprocess isolation
│  │ detect_format│ │
│  │ info         │ │
│  └──────────────┘ │
└──────────────────┘
```

**MCP Security Design:**
- `PathValidator` prevents directory traversal attacks
- All path inputs are validated via `resolve()` + allowlist policy
- CLI calls execute in isolated subprocesses

### Foreman + Specialist Agent Orchestration System

ORF has a built-in complete Agent orchestration system that automatically routes to specialized processing units based on document format:

```
         ┌─────────────────┐
         │  ForemanAgent    │  ← Job orchestrator
         │  Assess           │
         │  complexity       │
         │  Decompose tasks  │
         │  Dispatch         │
         │  Specialist       │
         └──────┬──────────┘
                │
     ┌──────────┼──────────┐
     ▼          ▼          ▼
┌────────┐ ┌────────┐ ┌────────┐
│Format   │ │Data    │ │Markup  │
│Specialist│ │Specialist│ │Specialist│
│docx/odt │ │xlsx/csv│ │xml/html│
│epub/pptx│ │/json   │ │        │
└────────┘ └────────┘ └────────┘
                    ┌────────┐
                    │Email   │
                    │Specialist│
                    │eml/msg │
                    └────────┘
```

- **ForemanAgent**: receives job requests → evaluates complexity (SIMPLE / MODERATE / COMPLEX) → decomposes into sub-tasks → routes to Specialist → aggregates results
- **FormatSpecialist**: docx, odt, epub, pptx
- **DataSpecialist**: xlsx, csv, json
- **MarkupSpecialist**: xml, html
- **EmailSpecialist**: eml, msg
- **Error Recovery**: error-code-based automatic recovery strategies (ABORT / SKIP / RETRY / MANUAL_INTERVENTION / FALLBACK)

### Audit Trail

All operations are logged to `logs/audit_{date}.log`, each entry containing:
- **correlation_id**: cross-system trace ID
- **agent_id**: caller Agent identifier
- Timestamp, operation type, result status

## Recent additions (v0.4.3)

### Inline image dedup (regression fix)

XLIFF→DOCX backfill now skips inline drawings that are already in the skeleton. Without this check, ORF re-injected 2 inline duplicates of the first 2 source images (IM 16, 组合 116) in the Haier DOCX — output had 13 `<w:drawing>` blocks instead of the source's 11. The floating-image path already had a similar dedup (positionH/V match); the inline path now mirrors it via document-wide `<wp:extent>` cx/cy match. Document-wide (not paragraph-local) is required because OPP's `paragraph_index` is off-by-one vs. ORF's `//w:p` enumeration.

Locked in by `suite:tests/turnkey/test_image_fidelity.py::test_drawing_count_equals_source` (regression guard).

## Recent additions (v0.4.0)

ORF v0.4.0 extended image processing capabilities to accommodate real LLM-extracted image metadata from OPP.

### Floating image support (`wp:anchor`)

The XLIFF→DOCX channel now supports **floating images** (absolute positioning, independent of paragraph flow), flagged by OPP via `is_floating=true` in `images.json`. When `ImagePlacement` contains `wp_anchor_h` / `wp_anchor_v` / `wp_anchor_relative_h` / `wp_anchor_relative_v` fields, ORF injects a `w:drawing > wp:anchor` element (with `positionH` / `positionV` / `wrapNone`) instead of the default `wp:inline`. This fixes the previous issue where 5 out of 12 floating images were silently discarded.

### MD image separation mode (`--separate-images`)

The `apply-md` command added `--separate-images` / `--images-dir` flags, enabling a **"DOCX + images separate" mode**. In this mode, `![alt](path)` references in the MD are extracted to a designated `images_dir/`, the pandoc-generated DOCX contains only text structure, and the image manifest is written separately. This mode is useful when: MD sources contain many images causing pandoc inline embedding bloat, image resources need to be published separately, or image version control must be maintained outside the DOCX. Enabled by default (`separate_images=True`), can be disabled via `ConverterOptions(separate_images=False)`.

```bash
# Enable MD image separation mode
orf apply-md translated.md --target-format docx --output result.docx \
  --separate-images --images-dir ./extracted_images
```

## Architecture

```
src/orf/
├── channels/          # Format conversion channels (MD→X, XLIFF→X)
├── converters/        # Base converters and streaming
│   └── base.py        # ConversionResult, ErrorDetail, WarningDetail
├── parsers/          # manifest.json, frontmatter parsing
├── detection/         # Auto-format detection
├── resources/        # Image resource management
├── skeleton/          # skeleton.zip loading and backfill
├── cloud/            # S3, Azure Blob clients
├── ai/               # Layout analysis and overflow correction
├── mcp/              # MCP Server (Agent integration layer)
│   ├── server.py     # Standard mcp library server, 7 tools
│   ├── schemas.py    # Pydantic type models
│   ├── security.py   # PathValidator path security
│   └── config.py     # MCP configuration
├── agents/           # Agent orchestration system
│   ├── foreman.py    # ForemanAgent job orchestrator
│   └── specialists/  # Format-specific specialist Agents
│       ├── format_specialist.py    # docx/odt/epub/pptx
│       ├── data_specialist.py      # xlsx/csv/json
│       ├── markup_specialist.py    # xml/html
│       └── email_specialist.py     # eml/msg
├── workflow/         # Workflow package
├── logging/          # Logging system (includes audit trail)
└── error_handlers/   # Error handling and recovery strategies
```

## Project Status (v0.4.17)

- **Agent-Oriented Architecture**: MCP Server + Foreman/Specialist
- **Precise Image Positioning**: supports position-based image backfill for DOCX/PPTX/HTML/EPUB
- **MCP Tools**: 6 type-safe Agent tools (Pydantic model validation)
- **Path Security**: PathValidator prevents directory traversal
- **Audit Logs**: correlation_id + agent_id full-chain tracing
- 400+ test cases (including MCP integration tests + end-to-end pipeline tests)
- MD backfill: 16 formats (DOCX, ODT, EPUB, HTML, RTF, PDF, PPTX, ICML, SRT, XLSX, CSV, JSON, XML, IPYNB, EML, MSG)
- XLIFF backfill: 9 formats (DOCX, PPTX, EPUB, HTML, ODT, PDF, JSON, XLSX, EML)
- Cloud storage: S3 + Azure Blob integration
- AI: Layout overflow detection and correction
- Data formats: XLSX, CSV, JSON
- Structured markup: XML
- Jupyter notebooks: IPYNB
- Email formats: EML, MSG
- Comprehensive error handling and logging system

## Development

```bash
# Install development dependencies
pip install -e ".[dev,mcp]"

# Run tests
pytest tests/

# Test MCP only
pytest tests/test_orf_mcp_server.py -v

# Test end-to-end pipeline only
pytest tests/test_e2e_omni_pipeline.py -v

# Code linting
ruff check src/orf
mypy src/orf --ignore-missing-imports

# Build package
python -m build
```

## Pipeline — Omni Localization Suite

ORF is **Step 3** (final step) of the Omni Localization Suite pipeline:

```
┌────────────────────────────────────────────────────────────────────────┐
│                     OMNI LOCALIZATION SUITE                             │
│                                                                        │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐               │
│  │     OPP     │───▶│     OL      │───▶│     ORF      │               │
│  │  (Extract)  │    │ (Translate) │    │ (Backfill)  │               │
│  └─────────────┘    └─────────────┘    └─────────────┘               │
│                                                                        │
│  Step 1: OPP        Step 2: OL            Step 3: ORF                  │
│  Extract →          Translate →           Backfill →                  │
│  MD + XLIFF +       MD + XLIFF            DOCX/PPTX                   │
│  skeleton.zip                                                    │
└────────────────────────────────────────────────────────────────────────┘
```

### Complete Workflow

```bash
# Step 1: OPP - Extract document to MD/XLIFF + skeleton.zip
opp --target-format=both --source-lang=en --target-lang=zh document.docx

# Step 2: OL - Translate to target language
ol translate-md document.md -s en -t zh -o translated/

# Step 3: ORF - Backfill translated content to target format ← YOU ARE HERE
orf apply-xliff document.docx --xliff translated/document.xlf --output result.docx
```

## Related Projects

- [OPP (Omni-Pre-Processor)](https://github.com/1StepMore/Omni_Pre_Processor) - **PREREQUISITE**. Produces skeleton.zip and manifest.json that ORF uses.
- [OL (Omni-Localizer)](https://github.com/1StepMore/Omni_Localizer) - **PREREQUISITE**. Produces translated MD/XLIFF that ORF backfills.

---

## Validation Master Plan

A comprehensive validation master plan for ORF is available in the Omni Suite docs at `../docs/ORF_VALIDATION_MASTER_PLAN.md`. It covers **14 user questions** across **68 executable scenarios** in the scenario-per-question format:

| Part | Focus | Questions |
|------|-------|-----------|
| 1 | Core Backfill Pipeline (MD path, 16 formats) | Q1-ORF — Q5-ORF |
| 2 | XLIFF Backfill | Q6-ORF — Q7-ORF |
| 3 | MCP Surface Mastery (7 MCP tools) | Q8-ORF |
| 4 | Agent-as-User Workflows | Q9-ORF |
| 5 | CLI Surface Mastery | Q10-ORF |
| 6 | Error & Boundary Matrix | Q11-ORF — Q12-ORF |
| 7 | Production Validation | Q13-ORF — Q14-ORF |

**How to use:**
1. Open `../docs/ORF_VALIDATION_MASTER_PLAN.md` (from the Suite root)
2. Pick a user question (e.g. "Can I backfill MD to DOCX?")
3. Execute the scenario as a CLI command or Python script
4. Compare actual vs. expected result and mark the verdict

Each scenario includes prerequisites, expected output, and a `**PASS / FAIL:**` verdict box. Run through all scenarios to validate production readiness.

## License

MIT
