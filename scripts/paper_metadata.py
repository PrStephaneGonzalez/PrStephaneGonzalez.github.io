"""Keep Quarto's Scholar tags faithful to the abstract pages and their date precision."""
import os
from pathlib import Path
import re


def normalize(html):
    head, end, body = html.partition("</head>")
    abstract = re.search(r'<meta name="citation_abstract_html_url" content="([^"]+)">', head)
    if not end or not abstract:
        return html
    # Quarto uses the site URL as a full-text fallback even on abstract-only pages.
    head = head.replace(
        f'<meta name="citation_fulltext_html_url" content="{abstract[1]}">', ""
    )
    # A year-only CSL date is padded to January 1 in the HTML, but not in BibTeX.
    year = re.search(r"^\s*date = \{(\d{4})\},", body, re.MULTILINE)
    if year:
        for tag in ("citation_publication_date", "citation_cover_date"):
            head = head.replace(
                f'<meta name="{tag}" content="{year[1]}-01-01">',
                f'<meta name="{tag}" content="{year[1]}">',
            )
    return head + end + body


if __name__ == "__main__":
    root = Path(os.environ["QUARTO_PROJECT_OUTPUT_DIR"])
    for directory in ("publications", "working-papers"):
        for path in (root / directory).glob("*.html"):
            original = path.read_text(encoding="utf-8")
            updated = normalize(original)
            if updated != original:
                path.write_text(updated, encoding="utf-8")
