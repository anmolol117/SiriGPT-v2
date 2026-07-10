"""File ingestion router (spec §8): extract usable text/context from an uploaded file by type."""
from pathlib import Path

from ..tools.image import _ocr

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".tiff", ".bmp", ".webp", ".heic"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aiff", ".aac", ".flac", ".ogg", ".webm"}
TEXT_EXT = {".py", ".js", ".ts", ".jsx", ".tsx", ".c", ".cpp", ".h", ".hpp", ".java", ".go", ".rs",
            ".rb", ".php", ".swift", ".kt", ".css", ".html", ".xml", ".yaml", ".yml", ".json", ".md",
            ".txt", ".sh", ".sql", ".toml", ".ini", ".cfg", ".csv", ".tsv"}


def ingest(path: str) -> str:
    """Extract text/context from a file. Never raises — returns a readable note on failure."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".pdf":
            text = _pdf(p)
        elif ext in (".docx", ".doc"):
            text = _docx(p) if ext == ".docx" else _textutil(p)
        elif ext in (".rtf", ".odt"):
            text = _textutil(p)
        elif ext in (".xlsx", ".xlsm", ".xls"):
            text = _xlsx(p)
        elif ext in (".pptx", ".ppt"):
            text = _pptx(p) if ext == ".pptx" else _strings(p)
        elif ext == ".epub":
            text = _epub(p)
        elif ext in IMAGE_EXT:
            text = _ocr(str(p)) or "(no text found in image)"
        elif ext in AUDIO_EXT:
            from .stt import transcribe
            text = transcribe(str(p))
        else:
            with p.open("rb") as f:
                chunk = f.read(15_000)
                if b'\0' in chunk:
                    text = f"[unsupported binary file: {ext or 'unknown'}]"
                else:
                    text = chunk.decode("utf-8", errors="replace")
                    if f.read(1):
                        text += "\n\n...[file truncated due to context limits]"

        if len(text) > 15_000:
            return text[:15_000] + "\n\n...[file truncated due to context limits]"
        return text
    except Exception as e:
        return f"[could not read {p.name}: {e}]"


def _pdf(p: Path) -> str:
    from pypdf import PdfReader
    text = "\n".join(pg.extract_text() or "" for pg in PdfReader(str(p)).pages).strip()
    # ponytail: text PDFs handled; scanned/imageless PDFs need page rendering (PDFKit/CGPDF → _ocr) — add if needed.
    return text or "[PDF appears to be scanned/imageless; OCR of scanned PDFs is not yet wired]"


def _docx(p: Path) -> str:
    from docx import Document
    doc = Document(str(p))
    parts = [par.text for par in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            parts.append("\t".join(c.text for c in row.cells))
    return "\n".join(t for t in parts if t.strip())


def _xlsx(p: Path) -> str:
    import pandas as pd
    sheets = pd.read_excel(str(p), sheet_name=None)
    return "\n\n".join(f"# {name}\n{df.to_csv(index=False)}" for name, df in sheets.items())


def _pptx(p: Path) -> str:
    from pptx import Presentation
    parts = []
    for i, slide in enumerate(Presentation(str(p)).slides, 1):
        texts = [sh.text for sh in slide.shapes if sh.has_text_frame and sh.text.strip()]
        if texts:
            parts.append(f"# Slide {i}\n" + "\n".join(texts))
    return "\n\n".join(parts)


def _textutil(p: Path) -> str:
    import subprocess
    r = subprocess.run(["textutil", "-convert", "txt", "-stdout", str(p)], capture_output=True, text=True)
    return r.stdout.strip()


def _strings(p: Path) -> str:
    import subprocess
    r = subprocess.run(["strings", str(p)], capture_output=True, text=True)
    return r.stdout.strip()


def _epub(p: Path) -> str:
    import zipfile
    import re
    parts = []
    with zipfile.ZipFile(str(p)) as z:
        for f in z.namelist():
            if f.endswith((".html", ".htm", ".xhtml")):
                html = z.read(f).decode("utf-8", errors="ignore")
                text = re.sub(r'<[^>]+>', ' ', html)
                parts.append(re.sub(r'\s+', ' ', text).strip())
    return "\n\n".join(pt for pt in parts if pt)
