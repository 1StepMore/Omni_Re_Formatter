"""Overflow detection for translated documents.

This module reports layout overflow. It does not rewrite translated text.
"""

from dataclasses import dataclass
from pathlib import Path

from orf.ai.layout_analyzer import LayoutAnalyzer, OverflowIssue
from orf.logging import get_logger

logger = get_logger("ai.overflow_corrector")

# Language expansion ratios when translating from English
# These ratios help estimate how much text expands when translated
EXPANSION_RATIOS: dict[tuple[str, str], float] = {
    ("en", "zh"): 1.8,
    ("en", "de"): 1.25,
    ("en", "it"): 1.18,  # Issue #4: Italian (Romance, similar to fr/es)
    ("en", "ja"): 1.1,
    ("en", "ko"): 1.3,
    ("en", "fr"): 1.15,
    ("en", "ru"): 1.12,  # Issue #4: Russian (Cyrillic, slightly denser)
    ("en", "es"): 1.1,
}

# Fallback ratios for non-english source languages
FALLBACK_RATIOS: dict[tuple[str, str], float] = {
    ("zh", "en"): 0.6,
    ("de", "en"): 0.8,
    ("ja", "en"): 0.9,
    ("ko", "en"): 0.75,
    ("fr", "en"): 0.85,
    ("es", "en"): 0.9,
}


@dataclass
class OverflowIssueFixed:
    """Record of an overflow issue that was actually corrected.

    Neither this module nor any caller constructs one today: overflow is
    reported, not repaired, so a real suggested rewrite only exists once a
    rewriting step owns it. The type stays public for that reason.
    """

    file_path: str
    element_id: str
    original_text: str
    suggested_text: str
    overflow_percentage: float
    max_overflow: float
    method: str  # How the text was rewritten, e.g. "llm_shorten"


class OverflowCorrector:
    """Report text overflow in translated documents.

    Uses LayoutAnalyzer to find elements whose text overflows its layout
    container. Elements that exceed the accepted overflow are returned as
    unresolved issues: shortening them belongs at translate time, where the
    text can be rewritten in the target language. Truncating here would
    mutilate the translation and only pretend the layout problem was fixed.

    Usage:
        corrector = OverflowCorrector(layout_analyzer=analyzer)
        unresolved = corrector.correct_document("document.pdf", max_overflow=10.0)
    """

    def __init__(self, layout_analyzer: "LayoutAnalyzer | None" = None):
        """Initialize the overflow corrector.

        Args:
            layout_analyzer: Optional LayoutAnalyzer instance. If not provided,
                            it will be created on first use.
        """
        self._layout_analyzer = layout_analyzer

    @property
    def layout_analyzer(self) -> "LayoutAnalyzer":
        """Lazy initialization of LayoutAnalyzer."""
        if self._layout_analyzer is None:
            from orf.ai.layout_analyzer import LayoutAnalyzer

            self._layout_analyzer = LayoutAnalyzer()
        return self._layout_analyzer

    def estimate_expansion_ratio(self, text: str, source_lang: str, target_lang: str) -> float:
        """Estimate text expansion ratio for a language pair.

        Args:
            text: The text to estimate expansion for.
            source_lang: Source language code (e.g., "en", "zh").
            target_lang: Target language code (e.g., "zh", "de").

        Returns:
            Float ratio indicating expected text length change.
            Values > 1.0 mean expansion, < 1.0 mean contraction.
        """
        source_lang = source_lang.lower()
        target_lang = target_lang.lower()

        # Check exact pair match
        pair = (source_lang, target_lang)
        if pair in EXPANSION_RATIOS:
            ratio = EXPANSION_RATIOS[pair]
            logger.debug(f"Expansion ratio for {source_lang}->{target_lang}: {ratio}")
            return ratio

        # Check reverse pair (translation direction)
        reverse_pair = (target_lang, source_lang)
        if reverse_pair in EXPANSION_RATIOS:
            ratio = 1.0 / EXPANSION_RATIOS[reverse_pair]
            logger.debug(f"Reverse expansion ratio for {source_lang}->{target_lang}: {ratio}")
            return ratio

        # Check fallback ratios
        if pair in FALLBACK_RATIOS:
            ratio = FALLBACK_RATIOS[pair]
            logger.debug(f"Fallback ratio for {source_lang}->{target_lang}: {ratio}")
            return ratio

        # Default to no expansion
        logger.debug(f"No specific ratio for {source_lang}->{target_lang}, using 1.0")
        return 1.0

    def correct_document(self, path: Path | str, max_overflow: float = 10.0) -> list[OverflowIssue]:
        """Report overflow issues in a document.

        Analyzes the document using LayoutAnalyzer and returns the issues
        whose overflow_percentage exceeds max_overflow, unchanged. No text is
        rewritten: the caller decides what to do with an unresolved overflow
        (re-translate the element, relax the layout, or accept it).

        Args:
            path: Path to the document file.
            max_overflow: Maximum allowed overflow percentage. Elements
                         exceeding this are reported as unresolved.

        Returns:
            The unresolved OverflowIssue objects, one per element exceeding
            max_overflow. Empty when no element overflows.
        """
        path = Path(path)
        logger.info(f"Checking overflow in document: {path}")

        # Analyze document for overflow issues
        issues = self.layout_analyzer.analyze(path)

        if not issues:
            logger.info("No overflow issues found in document")
            return []

        # Keep the issues that exceed max_overflow, untouched
        unresolved = [issue for issue in issues if issue.overflow_percentage > max_overflow]

        if not unresolved:
            logger.info(f"All {len(issues)} issues are within max_overflow ({max_overflow}%)")
            return []

        details = ", ".join(
            f"{issue.element_id} ({issue.overflow_percentage:.1f}%)" for issue in unresolved
        )
        logger.warning(
            f"{len(unresolved)} element(s) exceed {max_overflow}% overflow, "
            f"left unresolved: {details}"
        )
        return unresolved


__all__ = [
    "EXPANSION_RATIOS",
    "OverflowCorrector",
    "OverflowIssueFixed",
]
