from dataclasses import dataclass, field

LOW_CONFIDENCE = 0.6  # OCR mean word confidence below this is flagged for review


@dataclass
class ParseLimits:
    max_pages: int = 1000
    max_sheet_rows: int = 5000
    ocr_languages: str = "eng+ita"
    read_hidden_sheets: bool = False  # tenant setting: hidden Excel sheets are left out unless turned on


@dataclass
class ExtractedPage:
    index: int                      # 1-based
    kind: str                       # page | section | slide | sheet
    label: str
    text: str                       # Markdown
    method: str = "native"          # native | ocr
    ocr_confidence: float | None = None
    tables: int = 0
    image: bytes | None = None      # WebP render for the preview (PDF pages)
    flags: list[str] = field(default_factory=list)

    def finalize(self) -> "ExtractedPage":
        if not self.text.strip() and "hidden_sheet" not in self.flags:
            self.flags.append("empty")  # a hidden sheet left out is not empty: it is flagged as hidden
        if self.ocr_confidence is not None and self.ocr_confidence < LOW_CONFIDENCE:
            self.flags.append("low_confidence")
        return self


@dataclass
class ParseResult:
    pages: list[ExtractedPage]
    warnings: list[str] = field(default_factory=list)
    chunks: list | None = None  # set by parse_isolated: chunked in the child too, under its limits

    def stats(self) -> dict:
        return {
            "pages": len(self.pages),
            # Pages whose text was read, wholly or partly, with OCR (a slide or page with a picture
            # of text counts; an empty page does not).
            "ocr_pages": sum(bool(p.text.strip()) and (p.method == "ocr" or p.ocr_confidence is not None) for p in self.pages),
            "tables": sum(p.tables for p in self.pages),
            "empty_pages": sum("empty" in p.flags for p in self.pages),
            "low_confidence_pages": sum("low_confidence" in p.flags for p in self.pages),
            "chars": sum(len(p.text) for p in self.pages),
            "warnings": self.warnings,
        }
