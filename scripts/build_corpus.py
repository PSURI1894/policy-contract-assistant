"""Build the policy/contract PDF corpus into ``data/raw/policies/``.

This is a **one-off corpus-prep tool**, not part of the application. It is committed
for provenance — so anyone can see exactly how the corpus was produced — but it is
*not* needed to run the assistant (the resulting PDFs are committed and ingestion
reads them directly).

Run with:

    uv run --with fpdf2 python scripts/build_corpus.py

It produces:

- ``gdpr.pdf`` — the consolidated text of the GDPR (Regulation (EU) 2016/679),
  downloaded from EUR-Lex. EU legislation is freely reproducible.
- three Common Paper standard agreements (Mutual NDA, Cloud Service Agreement, Data
  Processing Agreement), rendered from their markdown sources. Common Paper agreements
  are published under CC BY 4.0.

The Common Paper markdown encodes each clause's real section number in a
``<span ... id="4.2">`` attribute; the renderer surfaces those numbers inline so the
assistant can cite clauses precisely (e.g. "Cloud Service Agreement, p.3, §4.2").
"""

from __future__ import annotations

import re
import urllib.request
from pathlib import Path

from fpdf import FPDF

POLICIES_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "policies"
USER_AGENT = "Mozilla/5.0 (policy-contract-assistant corpus builder)"

# (url, output filename) — fetched and written verbatim.
PDF_DOWNLOADS = [
    ("https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32016R0679", "gdpr.pdf"),
]

# (url, output filename, document title) — markdown rendered to PDF.
MARKDOWN_AGREEMENTS = [
    (
        "https://raw.githubusercontent.com/CommonPaper/Mutual-NDA/main/Mutual-NDA.md",
        "common_paper_mutual_nda.pdf",
        "Common Paper Mutual Non-Disclosure Agreement",
    ),
    (
        "https://raw.githubusercontent.com/CommonPaper/CSA/main/CSA.md",
        "common_paper_cloud_service_agreement.pdf",
        "Common Paper Cloud Service Agreement",
    ),
    (
        "https://raw.githubusercontent.com/CommonPaper/DPA/main/DPA.md",
        "common_paper_data_processing_agreement.pdf",
        "Common Paper Data Processing Agreement",
    ),
]

LICENSE_NOTE = (
    "Source text (c) Common Paper, licensed under Creative Commons Attribution 4.0 "
    "(CC BY 4.0). Reproduced and typeset here unmodified in substance for use as a "
    "sample corpus."
)

# A header span carries the real clause number in its id attribute.
HEADER_RE = re.compile(r'<span class="header_([23])"[^>]*\bid="([^"]+)"[^>]*>(.*?)</span>', re.S)
TAG_RE = re.compile(r"<[^>]+>")
LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
LIST_MARKER_RE = re.compile(r"^\s*([0-9]+|[a-z])\.\s+")

# Map common non-Latin-1 characters so the core PDF font can render them.
_REPLACEMENTS = {
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "…": "...", "•": "-",
    " ": " ", " ": " ", " ": " ", "→": "->",
}


def sanitize(text: str) -> str:
    for bad, good in _REPLACEMENTS.items():
        text = text.replace(bad, good)
    return text.encode("latin-1", "replace").decode("latin-1")


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310 (trusted URLs)
        return response.read()


def render_line(raw: str) -> tuple[str, str]:
    """Return (kind, text) where kind is 'h2', 'h3', or 'p'.

    Header spans become headings prefixed with their real clause number; other
    spans and markdown markup are stripped, keeping the visible text.
    """
    match = HEADER_RE.search(raw)
    kind = "p"
    if match:
        level, section_id, heading = match.group(1), match.group(2), match.group(3)
        kind = "h2" if level == "2" else "h3"
        body_after = raw[match.end() :]
        text = f"{section_id} {heading}{body_after}"
    else:
        text = raw

    text = TAG_RE.sub("", text)
    text = LINK_RE.sub(r"\1", text)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    if kind == "p":
        # Keep ordinary numbered/lettered list markers; just tidy whitespace.
        text = text.strip()
    else:
        text = text.strip()
    return kind, sanitize(text)


class AgreementPDF(FPDF):
    def footer(self) -> None:  # noqa: D401 - fpdf hook
        self.set_y(-15)
        self.set_font("Helvetica", size=8)
        self.set_text_color(120)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")
        self.set_text_color(0)

    def block(self, height: float, text: str) -> None:
        """multi_cell that always uses the full content width and never throws on
        long, space-free tokens (URLs, rules) by allowing character-level wrapping."""
        self.set_x(self.l_margin)
        self.multi_cell(0, height, text, new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")


def render_markdown_to_pdf(markdown: str, title: str, out_path: Path) -> int:
    pdf = AgreementPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.set_margins(20, 18, 20)
    pdf.add_page()

    pdf.set_font("Helvetica", style="B", size=18)
    pdf.block(9, sanitize(title))
    pdf.ln(2)
    pdf.set_font("Helvetica", style="I", size=8)
    pdf.set_text_color(110)
    pdf.block(4.5, sanitize(LICENSE_NOTE))
    pdf.set_text_color(0)
    pdf.ln(4)

    for raw in markdown.splitlines():
        if not raw.strip():
            pdf.ln(3)
            continue
        kind, text = render_line(raw)
        if not text:
            continue
        if kind == "h2":
            pdf.ln(2)
            pdf.set_font("Helvetica", style="B", size=13)
            pdf.block(6.5, text)
            pdf.ln(1)
        elif kind == "h3":
            pdf.set_font("Helvetica", style="B", size=11)
            pdf.block(5.5, text)
        else:
            pdf.set_font("Helvetica", size=11)
            pdf.block(5.2, text)

    pdf.output(str(out_path))
    return pdf.page_no()


def main() -> None:
    POLICIES_DIR.mkdir(parents=True, exist_ok=True)

    for url, filename in PDF_DOWNLOADS:
        out = POLICIES_DIR / filename
        print(f"Downloading {filename} ...")
        out.write_bytes(fetch(url))
        print(f"  -> {out} ({out.stat().st_size:,} bytes)")

    for url, filename, title in MARKDOWN_AGREEMENTS:
        out = POLICIES_DIR / filename
        print(f"Rendering {filename} from {url} ...")
        markdown = fetch(url).decode("utf-8")
        pages = render_markdown_to_pdf(markdown, title, out)
        print(f"  -> {out} ({pages} pages, {out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
