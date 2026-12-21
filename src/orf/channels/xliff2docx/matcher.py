"""Backfill-matching functions for the XLIFF2DOCX converter.

Contains all paragraph-matching and text-backfill logic, including the
E2E-07 fuzzy matching algorithm.  Every function here is standalone
(takes all dependencies explicitly) so they can be called from the
XLIFF2DOCXConverter delegate methods.
"""

from __future__ import annotations

import re
from typing import Any

from lxml import etree

from orf.logging import get_logger
from orf.skeleton.inline_formatting import InlineElement

from ._ns import (
    FUZZY_MATCH_THRESHOLD,
    WORD_NS_MAP,
    W_NS,
    _INLINE_TAGS_RE,
)

logger = get_logger("channel.xliff2docx.matcher")

# Same marker shape the backfill branches use to decide whether the target
# carries real XLIFF inline markup (kept in sync with _INLINE_TAGS_RE).
_INLINE_MARKER_RE = re.compile(r"<\s*/?\s*(?:bx|ex)\b", re.IGNORECASE)


def _has_inline_markers(text: str) -> bool:
    return bool(_INLINE_MARKER_RE.search(text or ""))


def _strip_markers(text: str) -> str:
    """Defense-in-depth: remove leftover bx/ex markup from plain-text writes."""
    if not _has_inline_markers(text):
        return text
    return _INLINE_TAGS_RE.sub("", text)

# ── OPP#80 Wave 1: paragraph-scoped table-cell write-back ──────────
#
# Dispositions assigned by ``build_table_cell_plan`` to every table-cell
# trans-unit (CONTRACT.md §Table Cell Coordinates, v1.1):
PROCESS_WHOLE_CELL = "process_whole_cell"
PROCESS_PARAGRAPH = "process_paragraph"
SKIP_BARE_IN_PARA_CELL = "skip_bare_in_para_cell"
SKIP_DUPLICATE_PARA = "skip_duplicate_para"


def _distribute_text_across_runs(runs: list, target_text: str) -> None:
    """Distribute target_text across runs, preserving newlines.

    Instead of flattening all text into runs[0] and clearing the rest
    (which loses ``\\n``), this helper splits on newlines and distributes
    one line per run.  If there are more lines than runs, extra lines are
    appended (with ``\\n``) to the last run.  If there are more runs than
    lines, the tail runs are cleared.

    ORF#12: fixes newline flattening in xliff2docx backfill.
    """
    lines = target_text.split('\n')
    for i, line in enumerate(lines):
        if i < len(runs):
            runs[i].text = line
        else:
            runs[-1].text += '\n' + line
    for r in runs[len(lines):]:
        r.text = ""


def _run_shell_is_empty(run: etree._Element) -> bool:
    """True when ``run`` holds only run properties and empty text nodes.

    A run that still carries a drawing, break, tab, field char, ... is NOT
    empty: the caller must keep it (its text is cleared, the rest is
    preserved).
    """
    for child in run:
        if child.tag == f"{{{W_NS}}}rPr":
            continue
        if child.tag == f"{{{W_NS}}}t" and not child.text:
            continue
        return False
    return True


def _replace_runs_with_formatted(
    old_runs: list[etree._Element],
    formatted_runs: list[etree._Element],
) -> bool:
    """Replace ``old_runs`` (``w:t`` elements) with ``formatted_runs`` (``w:r``).

    The formatted runs are inserted into the paragraph owning ``old_runs[0]``
    at that run's position.  Every old ``w:t`` is then emptied and the run
    shells that end up holding nothing but ``w:rPr`` / empty ``w:t`` are
    removed, so the paragraph does not accumulate ghost runs (ORF#168).

    Returns False when the first old run has no paragraph ancestor.
    """
    if not old_runs:
        return False
    run_el = old_runs[0].getparent()
    if run_el is None:
        return False
    para = run_el.getparent()
    if para is None:
        return False

    anchor = list(para).index(run_el)
    for offset, formatted in enumerate(formatted_runs):
        para.insert(anchor + offset, formatted)

    for t_elem in old_runs:
        t_elem.text = ""

    seen: list[etree._Element] = []
    for t_elem in old_runs:
        parent = t_elem.getparent()
        if parent is not None and parent not in seen:
            seen.append(parent)
    for run in seen:
        if _run_shell_is_empty(run):
            grandparent = run.getparent()
            if grandparent is not None:
                grandparent.remove(run)
    return True


def collect_all_paragraphs(root: etree._Element) -> list[etree._Element]:
    """Collect ALL ``w:p`` elements mirroring OPP's ``result.paragraphs`` order.

    OPP's ``extract_paragraphs`` builds ``result.paragraphs`` in this exact order:
      1. Body-level ``<w:p>`` (via ``doc.paragraphs``, non-empty only)
      2. Table cell ``<w:p>`` (via ``body//w:tc//w:p``)
      3. Textbox ``<w:p>`` (via ``body//w:txbxContent//w:p``, all entries kept)
         (Bug #37: removed text-based dedup that broke non_body index ordering)

    ``non_body_N`` in the XLIFF resname is the GLOBAL index into this flat
    list, NOT an index into non-body-only paragraphs.

    Returns:
        List of ``w:p`` elements in OPP extraction order.
    """
    paragraphs: list[etree._Element] = []
    w_tag = f"{{{W_NS}}}"
    body = root.find("w:body", WORD_NS_MAP)

    # 1. Body-level <w:p> — non-empty only
    for p in body.xpath("./w:p", namespaces=WORD_NS_MAP):
        text = "".join(
            t.text or ""
            for t in p.iter(f"{w_tag}t")
            if not any(
                anc.tag == f"{w_tag}txbxContent"
                for anc in t.iterancestors()
            )
        ).strip()
        if text:
            paragraphs.append(p)

    # 2. Table cell paragraphs
    for tc in root.iter(f"{w_tag}tc"):
        for p in tc.iter(f"{w_tag}p"):
            paragraphs.append(p)

    # 3. Textbox paragraphs — each w:p is kept regardless of text content
    #    (Bug #37: text-based dedup broke non_body index ordering)
    for txbx in root.iter(f"{w_tag}txbxContent"):
        for p in txbx.iter(f"{w_tag}p"):
            text = "".join(
                t.text or "" for t in p.iter(f"{w_tag}t")
            ).strip()
            if text:
                paragraphs.append(p)

    return paragraphs


def backfill_by_position(
    body_paragraphs: list[etree._Element],
    para_index: int,
    target_text: str,
    build_formatted_runs_fn: Any,
    strip_inline_tags_fn: Any,
) -> bool:
    """Phase B.2: apply target_text to the ``w:p`` at the given index.

    Uses position-based lookup via ``resname="para_index_N"``.
    Bypasses all text-matching heuristics.

    BX/EX safety: if target_text contains ``<bx .../>`` / ``<ex .../>``
    tags, they are parsed into proper DOCX ``<w:rPr>`` formatted runs.
    """
    if not (0 <= para_index < len(body_paragraphs)):
        logger.warning(
            "resname para_index=%d out of range (have %d body-level paragraphs)",
            para_index, len(body_paragraphs),
        )
        return False
    para = body_paragraphs[para_index]
    runs = para.xpath(".//w:t", namespaces=WORD_NS_MAP)
    if not runs:
        return False

    # BX/EX leak fix: parse inline tags into formatted DOCX runs
    formatted_runs = build_formatted_runs_fn(target_text)
    has_real_inline_tags = _has_inline_markers(target_text)
    if formatted_runs and has_real_inline_tags:
        if _replace_runs_with_formatted(runs, formatted_runs):
            return True
        # Fallback: strip tags if parent manipulation fails
        runs[0].text = strip_inline_tags_fn(target_text)
        for r in runs[1:]:
            r.text = ""
        return True

    # No bx/ex tags — plain text path (never leak raw markup)
    _distribute_text_across_runs(
        runs,
        strip_inline_tags_fn(target_text) if has_real_inline_tags else target_text,
    )
    return True


def backfill_by_non_body_position(
    paragraphs: list[etree._Element],
    para_idx: int,
    target_text: str,
    build_formatted_runs_fn: Any,
    strip_inline_tags_fn: Any,
) -> bool:
    """Phase B.3: apply target_text to the ``w:p`` at the given flat-list index.

    Used when the OPP source has ``resname="non_body_N"``.
    The index is the GLOBAL position in OPP's flat ``result.paragraphs`` list.
    """
    if not (0 <= para_idx < len(paragraphs)):
        logger.warning(
            "non_body paragraph index %d out of range (have %d total paragraphs)",
            para_idx, len(paragraphs),
        )
        return False
    para = paragraphs[para_idx]
    runs = para.xpath("./w:r/w:t", namespaces=WORD_NS_MAP)
    if not runs:
        return False

    # BX/EX leak fix: parse inline tags into formatted DOCX runs
    formatted_runs = build_formatted_runs_fn(target_text)
    has_real_inline_tags = _has_inline_markers(target_text)
    if formatted_runs and has_real_inline_tags:
        if _replace_runs_with_formatted(runs, formatted_runs):
            return True
        runs[0].text = strip_inline_tags_fn(target_text)
        for r in runs[1:]:
            r.text = ""
        return True

    _distribute_text_across_runs(
        runs,
        strip_inline_tags_fn(target_text) if has_real_inline_tags else target_text,
    )
    return True


def build_table_cell_plan(
    trans_units: list[dict[str, Any]],
) -> dict[int, str]:
    """Classify every table-cell trans-unit for paragraph-scoped backfill.

    Contract (CONTRACT.md §Table Cell Coordinates, v1.1):

    * A cell carrying at least one ``_para{p}`` unit is PER-PARAGRAPH. Inside
      such a cell a bare ``table_..._c{c}`` unit is skipped
      (``SKIP_BARE_IN_PARA_CELL``) — a whole-cell write would clear the
      per-paragraph writes. The first occurrence of each ``(t, r, c, para)``
      key is written (``PROCESS_PARAGRAPH``); later duplicates are skipped
      (``SKIP_DUPLICATE_PARA``).
    * A cell carrying only bare units is WHOLE-CELL and keeps legacy behavior
      (``PROCESS_WHOLE_CELL``), duplicate bare units included.
    * Out-of-range paragraphs are NOT filtered here; the writer warns and
      returns False so the caller never guesses a paragraph.

    Returns:
        ``{unit_index: disposition}`` for every table-cell unit, keyed by
        the unit's 0-based position in ``trans_units``. Non-table units are
        absent. Pure — ``trans_units`` is never mutated.
    """
    cell_is_per_para: dict[tuple[int, int, int], bool] = {}
    for tu in trans_units:
        table_cell = tu.get("table_cell")
        if table_cell is None:
            continue
        t, r, c, para = table_cell
        if para is not None:
            cell_is_per_para[(t, r, c)] = True
        elif (t, r, c) not in cell_is_per_para:
            cell_is_per_para[(t, r, c)] = False

    plan: dict[int, str] = {}
    seen_para_keys: set[tuple[int, int, int, int]] = set()
    for unit_pos, tu in enumerate(trans_units):
        table_cell = tu.get("table_cell")
        if table_cell is None:
            continue
        t, r, c, para = table_cell
        if not cell_is_per_para[(t, r, c)]:
            plan[unit_pos] = PROCESS_WHOLE_CELL
            continue
        if para is None:
            plan[unit_pos] = SKIP_BARE_IN_PARA_CELL
            continue
        para_key = (t, r, c, para)
        if para_key in seen_para_keys:
            plan[unit_pos] = SKIP_DUPLICATE_PARA
            continue
        seen_para_keys.add(para_key)
        plan[unit_pos] = PROCESS_PARAGRAPH
    return plan


def _write_runs_in_paragraph(
    runs: list[etree._Element],
    target_text: str,
    build_formatted_runs_fn: Any,
    strip_inline_tags_fn: Any,
) -> None:
    """Write ``target_text`` into the runs of exactly one paragraph.

    Paragraph-scoped twin of the ``bx``/``ex`` branch in
    ``backfill_by_table_cell``. ``runs`` holds only one paragraph's ``w:t``
    elements, so inserting formatted runs and clearing tail runs can never
    reach a sibling paragraph of the cell.
    """
    formatted_runs = build_formatted_runs_fn(target_text)
    has_real_inline_tags = _has_inline_markers(target_text)
    if formatted_runs and has_real_inline_tags:
        if _replace_runs_with_formatted(runs, formatted_runs):
            return
        runs[0].text = strip_inline_tags_fn(target_text)
        for r in runs[1:]:
            r.text = ""
        return

    _distribute_text_across_runs(
        runs,
        strip_inline_tags_fn(target_text) if has_real_inline_tags else target_text,
    )


def backfill_by_table_cell(
    root: etree._Element,
    table_index: int,
    row: int,
    col: int,
    target_text: str,
    build_formatted_runs_fn: Any,
    strip_inline_tags_fn: Any,
    para: int | None = None,
) -> bool:
    """Issue A: apply target_text to the cell at ``(table_index, row, col)``.

    Resolves the cell exactly like OPP's ``table_{t}_r{r}_c{c}`` resname
    contract (raw node indices, no merged-cell/grid expansion):

    * ``root.iter("w:tbl")`` → the ``table_index``-th table
    * its direct ``./w:tr`` children → the ``row``-th
    * its direct ``./w:tc`` children → the ``col``-th

    Inline ``<bx>``/``<ex>`` tags are honoured via ``build_formatted_runs_fn``
    and newlines are distributed across runs exactly like
    ``_distribute_text_across_runs``.

    ``para`` selects the write scope (OPP#80 Wave 1, CONTRACT.md §Table Cell
    Coordinates):

    * ``None`` — legacy WHOLE-CELL write-back: every direct ``w:p`` of the
      cell is flattened into one run list. Byte-for-byte unchanged.
    * ``int`` — paragraph-scoped write-back: only ``paras[para]`` (the
      ``para``-th direct ``w:p`` child, empty paragraphs included) is
      touched; every sibling paragraph is left untouched. An out-of-range
      ``para`` or a paragraph with no runs warns and returns False — it is
      never silently widened back to the whole cell.

    Returns False (with a warning) when the table, row, cell or its runs
    are missing.
    """
    tables = list(root.iter(f"{{{W_NS}}}tbl"))
    if not (0 <= table_index < len(tables)):
        logger.warning(
            "resname table_%d out of range (have %d tables)",
            table_index, len(tables),
        )
        return False
    table = tables[table_index]

    rows = table.findall(f"{{{W_NS}}}tr")
    if not (0 <= row < len(rows)):
        logger.warning(
            "resname table_%d_r%d out of range (have %d rows)",
            table_index, row, len(rows),
        )
        return False
    tr = rows[row]

    cells = tr.findall(f"{{{W_NS}}}tc")
    if not (0 <= col < len(cells)):
        logger.warning(
            "resname table_%d_r%d_c%d out of range (have %d cells)",
            table_index, row, col, len(cells),
        )
        return False
    tc = cells[col]

    if para is not None:
        # Direct ``w:p`` children in document order — the same enumeration
        # OPP used to number ``_para{p}`` (raw children, empty paragraphs
        # included). ``tc.findall`` never descends into a nested table.
        paras = tc.findall(f"{{{W_NS}}}p")
        if not (0 <= para < len(paras)):
            logger.warning(
                "resname table_%d_r%d_c%d_para%d out of range (have %d paras)",
                table_index, row, col, para, len(paras),
            )
            return False
        target_para = paras[para]
        para_runs = target_para.xpath("./w:r/w:t", namespaces=WORD_NS_MAP)
        if not para_runs:
            logger.warning(
                "resname table_%d_r%d_c%d_para%d has no runs to backfill",
                table_index, row, col, para,
            )
            return False
        _write_runs_in_paragraph(
            para_runs, target_text,
            build_formatted_runs_fn, strip_inline_tags_fn,
        )
        return True

    # Direct paragraphs of the cell only — do NOT descend into a nested tbl.
    runs: list[etree._Element] = []
    for p in tc.findall(f"{{{W_NS}}}p"):
        runs.extend(p.xpath("./w:r/w:t", namespaces=WORD_NS_MAP))
    if not runs:
        logger.warning(
            "resname table_%d_r%d_c%d has no runs to backfill",
            table_index, row, col,
        )
        return False

    # BX/EX leak fix: parse inline tags into formatted DOCX runs
    formatted_runs = build_formatted_runs_fn(target_text)
    has_real_inline_tags = _has_inline_markers(target_text)
    if formatted_runs and has_real_inline_tags:
        if _replace_runs_with_formatted(runs, formatted_runs):
            return True
        runs[0].text = strip_inline_tags_fn(target_text)
        for r in runs[1:]:
            r.text = ""
        return True

    _distribute_text_across_runs(
        runs,
        strip_inline_tags_fn(target_text) if has_real_inline_tags else target_text,
    )
    return True


def backfill_fallback_textboxes(
    root: etree._Element,
    chinese_to_target: dict[str, str],
) -> None:
    """Apply translations to ``<mc:Fallback>`` textbox paragraphs.

    Choice-branch textbox paragraphs are collected and translated by
    ``backfill_by_non_body_position``, but their Fallback-branch counterparts
    (with identical original text) are skipped by the text-based dedup.
    This function finds Fallback textbox paragraphs and applies the same
    translation from the pre-built mapping.
    """
    w_tag = f"{{{W_NS}}}"
    WORD_NS_MAP_LOCAL = {"w": W_NS}

    for txbx in root.iter(f"{w_tag}txbxContent"):
        parent = txbx.getparent()
        in_fallback = False
        while parent is not None:
            if parent.tag.endswith("Fallback"):
                in_fallback = True
                break
            parent = parent.getparent()
        if not in_fallback:
            continue

        for p in txbx.iter(f"{w_tag}p"):
            text = "".join(t.text or "" for t in p.iter(f"{w_tag}t")).strip()
            if not text:
                continue
            target_text = chinese_to_target.get(text)
            if target_text is None:
                continue
            runs = p.xpath("./w:r/w:t", namespaces=WORD_NS_MAP_LOCAL)
            if runs:
                _distribute_text_across_runs(runs, _strip_markers(target_text))


def fallback_backfill(target_text: str) -> bool:
    """Last-resort fallback: log a warning and skip.

    The previous implementation wrote the LLM target to the FIRST
    non-empty paragraph in the document, clobbering unrelated content.
    The new behavior leaves the OPP source paragraph untouched.
    """
    logger.warning(
        "No matching paragraph for LLM target; skipping. "
        "Original OPP source text is preserved. Target: %r",
        target_text[:80],
    )
    return False


def backfill_translation(
    root: etree._Element,
    body_paragraphs: list[etree._Element],
    source_text: str,
    target_text: str,
    inline_elements: list[InlineElement],
    wt_text_map: dict[str, etree._Element],
    body_paragraph_text_map: dict[str, etree._Element],
    all_paragraph_text_map: dict[str, etree._Element],
    build_formatted_runs_fn: Any,
    strip_inline_tags_fn: Any,
) -> bool:
    r"""Backfill a single translation into the parsed document root.

    POST_MORTEM ORF-2: matching is now layered:
      1. Try exact match via pre-built O(1) lookup indexes.
      2. Try SequenceMatcher ratio >= FUZZY_MATCH_THRESHOLD for cases
         where the LLM rephrased (punctuation, missing/extra words).
      3. Last resort: skip so we never clobber unrelated content.
    """
    if not source_text and not target_text:
        return False

    found = False
    source_stripped = re.sub(r'<[^>]+>', '', source_text) if source_text else ""
    source_normalized = re.sub(r"\s+", " ", source_stripped).strip()

    if inline_elements:
        found = backfill_with_inline_elements(
            root, source_normalized, target_text, inline_elements,
            all_paragraph_text_map,
            build_formatted_runs_fn,
        )
    else:
        # Pattern C: O(1) exact match on individual <w:t> elements
        t_elem = wt_text_map.get(source_normalized)
        if t_elem is None:
            t_elem = wt_text_map.get(source_stripped)
        if t_elem is not None:
            found = True
            formatted_runs = (
                build_formatted_runs_fn(target_text)
                if _has_inline_markers(target_text)
                else []
            )
            if formatted_runs:
                _replace_runs_with_formatted([t_elem], formatted_runs)
            else:
                t_elem.text = _strip_markers(target_text)

    if not found:
        # Pattern A: O(1) exact match on body paragraphs
        p = body_paragraph_text_map.get(source_normalized)
        if p is None:
            p = body_paragraph_text_map.get(source_stripped)
        if p is not None:
            found = backfill_split_runs(
                p, source_normalized, target_text,
                build_formatted_runs_fn,
            )

    if not found:
        found = fuzzy_backfill(
            root, source_normalized, target_text,
            FUZZY_MATCH_THRESHOLD,
        )

    if not found:
        found = fallback_backfill(target_text)

    return found


def fuzzy_backfill(
    root: etree._Element,
    source_normalized: str,
    target_text: str,
    threshold: float = FUZZY_MATCH_THRESHOLD,
) -> bool:
    """Apply target_text to the paragraph whose text is most similar to
    source_normalized.  Returns True if applied.

    Uses three layered signals, in order:
      1. SequenceMatcher ratio on whitespace-normalized text.
      2. CJK character-set Jaccard similarity.
      3. Plain SequenceMatcher ratio without normalization.
    """
    import difflib
    paragraphs = root.xpath("//w:p", namespaces=WORD_NS_MAP)
    cjk_re = __import__("re").compile(r"[\u4e00-\u9fff]")
    source_chars = set(cjk_re.findall(source_normalized))

    best_para = None
    best_score = 0.0
    for p in paragraphs:
        runs = p.xpath(".//w:t", namespaces=WORD_NS_MAP)
        para_text = "".join(r.text or "" for r in runs)
        para_norm = re.sub(r"\s+", " ", para_text).strip()
        if not para_norm or not source_normalized:
            continue
        sm_ratio = difflib.SequenceMatcher(None, source_normalized, para_norm).ratio()
        para_chars = set(cjk_re.findall(para_norm))
        jaccard = (
            len(source_chars & para_chars) / len(source_chars | para_chars)
            if (source_chars | para_chars) else 0.0
        )
        raw_ratio = difflib.SequenceMatcher(None, source_normalized, para_text).ratio()
        score = max(sm_ratio, jaccard, raw_ratio)
        if score > best_score:
            best_score = score
            best_para = p

    if best_para is not None and best_score >= threshold:
        runs = best_para.xpath(".//w:t", namespaces=WORD_NS_MAP)
        if not runs:
            return False
        para_text = "".join(r.text or "" for r in runs)
        if len(para_text.strip()) < 4:
            return False
        _distribute_text_across_runs(runs, _strip_markers(target_text))
        return True
    return False


def backfill_with_inline_elements(
    root: etree._Element,
    source_normalized: str,
    target_text: str,
    inline_elements: list[InlineElement],
    all_paragraph_text_map: dict[str, etree._Element],
    build_formatted_runs_fn: Any,
) -> bool:
    """Backfill when source has inline formatting tags.

    Finds paragraphs where the source text (with inline tags stripped) matches,
    then applies translations preserving inline structure.
    """
    found = False
    # Pattern B: O(1) exact match on all paragraphs
    p = all_paragraph_text_map.get(source_normalized)
    if p is not None:
        found = backfill_split_runs(
            p, source_normalized, target_text,
            build_formatted_runs_fn,
        )
        if found:
            return found

    # Fallback: sequential scan
    for p in root.xpath("//w:p", namespaces=WORD_NS_MAP):
        text_runs = p.xpath(".//w:t", namespaces=WORD_NS_MAP)
        text_content = "".join(t.text or "" for t in text_runs)

        if source_normalized in text_content:
            found = backfill_split_runs(
                p, source_normalized, target_text,
                build_formatted_runs_fn,
            )
            if found:
                break

    return found


def backfill_split_runs(
    paragraph: etree._Element,
    source_normalized: str,
    target_text: str,
    build_formatted_runs_fn: Any,
) -> bool:
    """Backfill text that may be split across multiple ``<w:t>`` runs.

    Finds the first run containing source_normalized, replaces it with
    target_text, and clears subsequent runs.  Strips XLIFF bx/ex tags and
    applies proper DOCX run formatting.

    E2E-07 fix: when exact match fails, try fuzzy matching if the lengths
    are close (within 5 chars).  This handles cases where the XLIFF source
    contains content that doesn't exactly match the DOCX paragraph.
    """
    runs = paragraph.xpath(".//w:t", namespaces=WORD_NS_MAP)
    concat = "".join(r.text or "" for r in runs)

    match_pos = concat.find(source_normalized)
    if match_pos >= 0:
        # Exact match — use it
        pass
    elif len(source_normalized) > 3 and abs(len(source_normalized) - len(concat)) <= 5:
        # E2E-07 fix: fuzzy match when lengths are close
        import difflib
        best_ratio = 0.0
        best_pos = -1
        # FIXED: step=1 for sub-character-level accuracy
        for start in range(len(concat) - len(source_normalized) + 1):
            window = concat[start:start + len(source_normalized) + 5]
            ratio = difflib.SequenceMatcher(None, source_normalized, window[:len(source_normalized)]).ratio()
            if ratio > best_ratio and ratio >= 0.85:
                best_ratio = ratio
                best_pos = start
        if best_pos >= 0:
            match_pos = best_pos
            logger.debug("E2E-07 fuzzy match: ratio=%.2f pos=%d", best_ratio, best_pos)
    else:
        return False

    if match_pos < 0:
        return False

    target_run_idx = None
    for i, r in enumerate(runs):
        run_text = r.text or ""
        run_start = concat.find(run_text, match_pos) if run_text else -1
        if run_start <= match_pos < run_start + len(run_text) or run_start < 0:
            target_run_idx = i
            break

    if target_run_idx is None:
        return False

    formatted_runs = build_formatted_runs_fn(target_text)
    if formatted_runs:
        _replace_runs_with_formatted(runs[target_run_idx:], formatted_runs)
        return True

    runs[target_run_idx].text = _strip_markers(target_text)
    for j in range(target_run_idx + 1, len(runs)):
        runs[j].text = ""
    return True
