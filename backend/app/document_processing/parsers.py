"""Multi-format document parsers with table-aware extraction & flagged OCR hook.

Supported formats (zero external dependencies required for DOCX/XLSX/PPTX/HTML):
    PDF (pypdf + flagged OCR hook), Markdown, Plain Text, CSV, JSON,
    DOCX (paragraphs + tables), XLSX (sheets + tables), PPTX (slides + tables),
    HTML (headings + paragraphs + tables).
"""
from __future__ import annotations

import csv
import json
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree as ET

from backend.app.core.config import settings
from backend.app.core.exceptions import DocumentProcessingError
from backend.app.core.logging import logger


@dataclass
class ParsedBlock:
    """Represents a coherent section or page of extracted text with structural metadata."""
    text: str
    page_number: int = 1
    section_header: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


def _format_table(rows: List[List[str]]) -> str:
    """Render rows as structured Markdown-style table preserving column headers."""
    cleaned = [[str(cell or "").replace("\n", " ").strip() for cell in row] for row in rows if any(str(c or "").strip() for c in row)]
    if not cleaned:
        return ""
    header = cleaned[0]
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * len(header)) + " |"]
    for row in cleaned[1:]:
        padded = row + [""] * max(len(header) - len(row), 0)
        lines.append("| " + " | ".join(padded[: len(header)]) + " |")
    return "\n".join(lines)


class _StructuredHTMLParser(HTMLParser):
    """Stdlib HTML extractor preserving headings, paragraphs, lists, and tables."""

    def __init__(self) -> None:
        super().__init__()
        self.blocks: List[ParsedBlock] = []
        self._current_header = "Document"
        self._buf: List[str] = []
        self._in_tag: Optional[str] = None
        self._skip_depth = 0
        self._in_table = False
        self._table_rows: List[List[str]] = []
        self._current_row: List[str] = []
        self._cell_buf: List[str] = []
        self._in_cell = False

    def _flush_buf(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        if text:
            self.blocks.append(ParsedBlock(text=text, page_number=1, section_header=self._current_header))
        self._buf = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in ("h1", "h2", "h3", "h4"):
            self._flush_buf()
            self._in_tag = "heading"
        elif t == "table":
            self._flush_buf()
            self._in_table = True
            self._table_rows = []
        elif t == "tr" and self._in_table:
            self._current_row = []
        elif t in ("th", "td") and self._in_table:
            self._in_cell = True
            self._cell_buf = []
        elif t in ("p", "li", "br", "div"):
            if self._buf:
                self._flush_buf()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t in ("h1", "h2", "h3", "h4"):
            hdr = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if hdr:
                self._current_header = hdr
                self.blocks.append(ParsedBlock(text=f"# {hdr}", page_number=1, section_header=hdr))
            self._buf = []
            self._in_tag = None
        elif t in ("th", "td") and self._in_table and self._in_cell:
            self._current_row.append(re.sub(r"\s+", " ", "".join(self._cell_buf)).strip())
            self._in_cell = False
            self._cell_buf = []
        elif t == "tr" and self._in_table:
            if self._current_row:
                self._table_rows.append(self._current_row)
            self._current_row = []
        elif t == "table" and self._in_table:
            tbl = _format_table(self._table_rows)
            if tbl:
                self.blocks.append(
                    ParsedBlock(
                        text=tbl,
                        page_number=1,
                        section_header=self._current_header,
                        metadata={"has_table": True, "row_count": len(self._table_rows)},
                    )
                )
            self._in_table = False
            self._table_rows = []
        elif t in ("p", "li", "div") and not self._in_table:
            self._flush_buf()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_cell:
            self._cell_buf.append(data)
        else:
            self._buf.append(data)

    def close(self) -> None:
        super().close()
        self._flush_buf()


class DocumentParser:
    """Multi-format document parser extracting structured text, tables, and section boundaries."""

    @classmethod
    def parse(cls, file_path: str, file_type: str) -> List[ParsedBlock]:
        clean_type = file_type.lower().lstrip(".")
        if clean_type == "pdf":
            return cls.parse_pdf(file_path)
        elif clean_type in ("md", "markdown"):
            return cls.parse_markdown(file_path)
        elif clean_type == "txt":
            return cls.parse_text(file_path)
        elif clean_type == "csv":
            return cls.parse_csv(file_path)
        elif clean_type == "json":
            return cls.parse_json(file_path)
        elif clean_type == "docx":
            return cls.parse_docx(file_path)
        elif clean_type == "xlsx":
            return cls.parse_xlsx(file_path)
        elif clean_type == "pptx":
            return cls.parse_pptx(file_path)
        elif clean_type in ("html", "htm"):
            return cls.parse_html(file_path)
        else:
            raise DocumentProcessingError(f"Unsupported document format: {file_type}")

    @classmethod
    def parse_pdf(cls, file_path: str) -> List[ParsedBlock]:
        """Extract text page by page from PDF using pypdf, with feature-flagged OCR hook."""
        try:
            from pypdf import PdfReader

            reader = PdfReader(file_path)
            blocks = []
            for page_idx, page in enumerate(reader.pages):
                text = (page.extract_text() or "").strip()
                if not text:
                    continue
                lines = [l.strip() for l in text.splitlines() if l.strip()]
                header = lines[0] if lines and len(lines[0]) < 80 else None
                blocks.append(
                    ParsedBlock(
                        text=text,
                        page_number=page_idx + 1,
                        section_header=header,
                        metadata={"total_pages": len(reader.pages)},
                    )
                )
            if not blocks:
                ocr_enabled = bool(getattr(settings, "ENABLE_OCR", False))
                if ocr_enabled:
                    logger.info(f"PDF {file_path} has no embedded text; ENABLE_OCR=true (requires Tesseract)")
                    return [
                        ParsedBlock(
                            text="[Scanned PDF queued for OCR processing]",
                            page_number=1,
                            metadata={"needs_ocr": True, "ocr_status": "enabled_no_engine"},
                        )
                    ]
                logger.warning(f"PDF {file_path} contained no extractable text (OCR disabled by ENABLE_OCR=false)")
                return [
                    ParsedBlock(
                        text="[Empty or scanned PDF — enable ENABLE_OCR=true to extract text]",
                        page_number=1,
                        metadata={"needs_ocr": True, "ocr_status": "disabled_by_flag"},
                    )
                ]
            return blocks
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse PDF document: {str(e)}")

    @classmethod
    def parse_markdown(cls, file_path: str) -> List[ParsedBlock]:
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            blocks = []
            current_header = "Introduction"
            current_lines: List[str] = []
            for line in content.splitlines():
                header_match = re.match(r"^(#{1,3})\s+(.*)$", line)
                if header_match:
                    if current_lines:
                        text_block = "\n".join(current_lines).strip()
                        if text_block:
                            blocks.append(
                                ParsedBlock(
                                    text=text_block,
                                    page_number=1,
                                    section_header=current_header,
                                    metadata={"has_table": ("| ---" in text_block or "|---" in text_block)},
                                )
                            )
                    current_header = header_match.group(2).strip()
                    current_lines = [line]
                else:
                    current_lines.append(line)
            if current_lines:
                text_block = "\n".join(current_lines).strip()
                if text_block:
                    blocks.append(
                        ParsedBlock(
                            text=text_block,
                            page_number=1,
                            section_header=current_header,
                            metadata={"has_table": ("| ---" in text_block or "|---" in text_block)},
                        )
                    )
            return blocks or [ParsedBlock(text=content.strip(), page_number=1)]
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse Markdown document: {str(e)}")

    @classmethod
    def parse_text(cls, file_path: str) -> List[ParsedBlock]:
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read().strip()
            return [ParsedBlock(text=content, page_number=1)]
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse text document: {str(e)}")

    @classmethod
    def parse_csv(cls, file_path: str) -> List[ParsedBlock]:
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                rows = list(csv.reader(f))
            if not rows:
                return [ParsedBlock(text="[Empty CSV]", page_number=1)]
            headers = rows[0]
            blocks = []
            batch_size = 20
            for i in range(1, len(rows), batch_size):
                chunk_rows = rows[i : i + batch_size]
                table_text = _format_table([headers] + chunk_rows)
                blocks.append(
                    ParsedBlock(
                        text=table_text,
                        page_number=(i // batch_size) + 1,
                        section_header=f"Rows {i} to {min(i + batch_size - 1, len(rows) - 1)}",
                        metadata={"row_count": len(rows), "has_table": True},
                    )
                )
            return blocks or [ParsedBlock(text=_format_table(rows), page_number=1, metadata={"has_table": True})]
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse CSV document: {str(e)}")

    @classmethod
    def parse_json(cls, file_path: str) -> List[ParsedBlock]:
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                data = json.load(f)
            return [ParsedBlock(text=json.dumps(data, indent=2), page_number=1, section_header="JSON Content")]
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse JSON document: {str(e)}")

    @classmethod
    def parse_html(cls, file_path: str) -> List[ParsedBlock]:
        """Parse HTML preserving headings, prose, and structured tables."""
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            parser = _StructuredHTMLParser()
            parser.feed(content)
            parser.close()
            return parser.blocks or [ParsedBlock(text="[Empty HTML Document]", page_number=1)]
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse HTML document: {str(e)}")

    @classmethod
    def parse_docx(cls, file_path: str) -> List[ParsedBlock]:
        """Parse DOCX via stdlib ZIP/XML preserving paragraphs and tables with headers."""
        try:
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            with zipfile.ZipFile(file_path) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            body = root.find("w:body", ns)
            if body is None:
                return [ParsedBlock(text="[Empty DOCX]", page_number=1)]
            blocks: List[ParsedBlock] = []
            current_header = "Document"
            para_buf: List[str] = []

            def flush_paras():
                nonlocal para_buf
                if para_buf:
                    blocks.append(ParsedBlock(text="\n".join(para_buf), page_number=1, section_header=current_header))
                    para_buf = []

            for child in body:
                tag = child.tag.split("}")[-1]
                if tag == "p":
                    texts = [t.text or "" for t in child.findall(".//w:t", ns)]
                    line = "".join(texts).strip()
                    if not line:
                        continue
                    pstyle = child.find(".//w:pStyle", ns)
                    style_val = pstyle.attrib.get(f"{{{ns['w']}}}val", "") if pstyle is not None else ""
                    if "Heading" in style_val:
                        flush_paras()
                        current_header = line
                        para_buf.append(f"# {line}")
                    else:
                        para_buf.append(line)
                elif tag == "tbl":
                    flush_paras()
                    rows: List[List[str]] = []
                    for tr in child.findall("w:tr", ns):
                        cells = []
                        for tc in tr.findall("w:tc", ns):
                            cell_text = " ".join(
                                "".join(t.text or "" for t in p.findall(".//w:t", ns)).strip()
                                for p in tc.findall(".//w:p", ns)
                            ).strip()
                            cells.append(cell_text)
                        rows.append(cells)
                    tbl = _format_table(rows)
                    if tbl:
                        blocks.append(
                            ParsedBlock(
                                text=tbl,
                                page_number=1,
                                section_header=current_header,
                                metadata={"has_table": True, "row_count": len(rows)},
                            )
                        )
            flush_paras()
            return blocks or [ParsedBlock(text="[Empty DOCX]", page_number=1)]
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse DOCX document: {str(e)}")

    @classmethod
    def parse_xlsx(cls, file_path: str) -> List[ParsedBlock]:
        """Parse XLSX via stdlib ZIP/XML preserving sheet names and headered tables."""
        try:
            main_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            with zipfile.ZipFile(file_path) as zf:
                shared: List[str] = []
                if "xl/sharedStrings.xml" in zf.namelist():
                    ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    for si in ss_root.findall(f"{{{main_ns}}}si"):
                        shared.append("".join(t.text or "" for t in si.iter(f"{{{main_ns}}}t")))

                sheet_names: List[str] = []
                if "xl/workbook.xml" in zf.namelist():
                    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
                    sheet_names = [s.attrib.get("name", f"Sheet{i+1}") for i, s in enumerate(wb_root.iter(f"{{{main_ns}}}sheet"))]

                sheet_files = sorted(n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
                blocks: List[ParsedBlock] = []
                for idx, sf in enumerate(sheet_files):
                    s_root = ET.fromstring(zf.read(sf))
                    rows: List[List[str]] = []
                    for r_el in s_root.iter(f"{{{main_ns}}}row"):
                        row_vals: List[str] = []
                        for c_el in r_el.findall(f"{{{main_ns}}}c"):
                            ctype = c_el.attrib.get("t", "")
                            v_el = c_el.find(f"{{{main_ns}}}v")
                            if v_el is None or v_el.text is None:
                                inline = "".join(t.text or "" for t in c_el.iter(f"{{{main_ns}}}t"))
                                row_vals.append(inline)
                            elif ctype == "s":
                                s_idx = int(v_el.text)
                                row_vals.append(shared[s_idx] if s_idx < len(shared) else v_el.text)
                            else:
                                row_vals.append(v_el.text)
                        if any(val.strip() for val in row_vals):
                            rows.append(row_vals)
                    tbl = _format_table(rows)
                    if tbl:
                        sname = sheet_names[idx] if idx < len(sheet_names) else f"Sheet {idx + 1}"
                        blocks.append(
                            ParsedBlock(
                                text=tbl,
                                page_number=idx + 1,
                                section_header=sname,
                                metadata={"sheet": sname, "has_table": True, "row_count": len(rows)},
                            )
                        )
            return blocks or [ParsedBlock(text="[Empty XLSX]", page_number=1)]
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse XLSX document: {str(e)}")

    @classmethod
    def parse_pptx(cls, file_path: str) -> List[ParsedBlock]:
        """Parse PPTX via stdlib ZIP/XML preserving slide numbers, text, and tables."""
        try:
            a_ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
            with zipfile.ZipFile(file_path) as zf:
                slides = sorted(
                    (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                    key=lambda x: int(re.findall(r"\d+", x)[-1]),
                )
                blocks: List[ParsedBlock] = []
                for idx, sfile in enumerate(slides, start=1):
                    root = ET.fromstring(zf.read(sfile))
                    parts: List[str] = []
                    has_table = False
                    for tbl_el in root.iter(f"{{{a_ns}}}tbl"):
                        has_table = True
                        rows: List[List[str]] = []
                        for tr in tbl_el.findall(f"{{{a_ns}}}tr"):
                            row_cells = [
                                " ".join(t.text or "" for t in tc.iter(f"{{{a_ns}}}t")).strip()
                                for tc in tr.findall(f"{{{a_ns}}}tc")
                            ]
                            rows.append(row_cells)
                        formatted = _format_table(rows)
                        if formatted:
                            parts.append(formatted)
                    # Non-table slide text
                    texts = [
                        t.text.strip()
                        for t in root.iter(f"{{{a_ns}}}t")
                        if t.text and t.text.strip()
                    ]
                    if texts and not has_table:
                        parts.append("\n".join(texts))
                    elif texts and has_table:
                        parts.insert(0, texts[0])
                    if parts:
                        blocks.append(
                            ParsedBlock(
                                text="\n\n".join(parts),
                                page_number=idx,
                                section_header=f"Slide {idx}",
                                metadata={"slide_number": idx, "has_table": has_table},
                            )
                        )
            return blocks or [ParsedBlock(text="[Empty PPTX]", page_number=1)]
        except Exception as e:
            raise DocumentProcessingError(f"Failed to parse PPTX document: {str(e)}")
