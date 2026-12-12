"""Citation checks for classical passages.

A classical citation is valid only when it names a verse number that the source itself
gives (``reference_kind == "verse"``). Internal references such as ``Ca.1.4.7+1`` mark
unnumbered text, and source-native IDs with undocumented meaning (``Ah.1.1.029and-1-a``)
are uncertain. Neither may be presented as a verse number.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class CitationCheck:
    ok: bool
    reason: str
    cited: str
    passage_id: str | None = None
    canonical_reference: str | None = None
    cite_as: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


class ClassicalCitationIndex:
    """Look up cited references against parsed classical passages."""

    def __init__(self, passages: Iterable[Mapping[str, Any]]) -> None:
        self.by_canonical: dict[str, Mapping[str, Any]] = {}
        self.by_internal: dict[str, Mapping[str, Any]] = {}
        self.by_line_id: dict[str, Mapping[str, Any]] = {}
        for passage in passages:
            internal = str(passage["internal_reference"])
            self.by_internal[internal] = passage
            canonical = passage.get("canonical_reference")
            if canonical and passage.get("citable_as_verse"):
                self.by_canonical[str(canonical)] = passage
            for line_id in passage.get("line_ids") or []:
                self.by_line_id[str(line_id)] = passage

    def verify(self, cited: str, language: str = "en") -> CitationCheck:
        reference = (cited or "").strip()
        if not reference:
            return CitationCheck(False, "empty_reference", reference)
        passage = self.by_canonical.get(reference)
        if passage is not None:
            return CitationCheck(
                True, "verse", reference, passage["passage_id"], reference, format_classical_citation(passage, language)
            )
        passage = self.by_internal.get(reference) or self.by_line_id.get(reference)
        if passage is None:
            return CitationCheck(False, "not_found", reference)
        kind = passage.get("reference_kind")
        if kind == "verse":
            # A half-line ID such as Ca.1.1.3ab resolves to its verse.
            canonical = str(passage["canonical_reference"])
            return CitationCheck(
                True, "line_of_verse", reference, passage["passage_id"], canonical, format_classical_citation(passage, language)
            )
        return CitationCheck(
            False,
            "internal_reference_not_a_verse_number" if kind == "unnumbered" else "reference_uncertain",
            reference,
            passage["passage_id"],
            None,
            format_classical_citation(passage, language),
        )


def format_classical_citation(passage: Mapping[str, Any], language: str = "en") -> str:
    """Display text for a passage, from the precomputed display_reference."""
    display = passage.get("display_reference") or {}
    key = "text_hi" if language == "hi" else "text_en"
    return str(display.get(key) or display.get("label") or passage["internal_reference"])
