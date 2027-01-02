#!/usr/bin/env python3
"""Check the rendered Quarto site without contacting third-party services."""
import argparse
import json
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET

BASE = "https://stephanegonzalez.eu/"
HOSTS = {"stephanegonzalez.eu", "www.stephanegonzalez.eu",
         "prstephanegonzalez.github.io"}
# Preserve published URLs even when the pages no longer link to them directly.
PROTECTED = (
    "logic-and-set-theory.html",
    "teaching-logic-and-set.html",
    "workshop-economic-theory-2026.html",
    "assets/books/chapter-1-choice-risk-uncertainty-en.pdf",
    "assets/books/chapter-2-collective-choice-and-judgment-en.pdf",
    "assets/books/chapter-3-strategic-interaction-en.pdf",
    "assets/books/jeux-cooperatifs-et-coeur-chapitre-1-fr.pdf",
    "assets/books/mathematical-appendix-en.pdf",
    "assets/books/applied-economic-theory-en.pdf",
)
ATTRIBUTES = {
    "a": ("href",), "area": ("href",), "link": ("href",),
    "script": ("src",), "img": ("src",), "iframe": ("src",),
    "source": ("src",), "audio": ("src",), "video": ("src", "poster"),
    "track": ("src",), "object": ("data",), "embed": ("src",),
    "input": ("src",),
}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.base = None
        self.meta = {}
        self.has_abstract = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta" and values.get("name") and values.get("content"):
            self.meta.setdefault(values["name"], []).append(values["content"])
        if "abstract" in (values.get("class") or "").split():
            self.has_abstract = True
        if tag == "base" and self.base is None:
            self.base = values.get("href")
        for attr in ATTRIBUTES.get(tag, ()):
            if values.get(attr):
                self.links.append((tag + "[" + attr + "]", values[attr]))
        if tag in {"img", "source"} and values.get("srcset"):
            # Avoid incorrectly splitting inline data URLs on their commas.
            srcset = values["srcset"]
            if not srcset.lstrip().startswith("data:"):
                for candidate in srcset.split(","):
                    parts = candidate.strip().split()
                    if parts:
                        self.links.append((tag + "[srcset]", parts[0]))
        if tag == "meta" and values.get("http-equiv", "").lower() == "refresh":
            match = re.search(r";\s*url\s*=\s*(.+)", values.get("content", ""), re.I)
            if match:
                self.links.append(("meta[refresh]", match.group(1).strip(" \'\"")))


def local_target(root, url):
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or parts.hostname not in HOSTS:
        return None
    relative = unquote(parts.path).lstrip("/")
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"path escapes site root: {url}")
    if candidate.is_dir() or parts.path.endswith("/"):
        candidate = candidate / "index.html"
    return candidate


def check_site(root):
    root = root.resolve()
    errors = set()
    checked = set()
    html_files = sorted(root.rglob("*.html"))

    def check(source, context, url, kind):
        if not url.strip() or url.startswith("#"):
            return
        try:
            target = local_target(root, urljoin(context, url.strip()))
        except ValueError as exc:
            errors.add(f"{source}: {exc}")
            return
        if target is None:
            return
        checked.add(target)
        if not target.is_file():
            errors.add(f"{source}: {kind} {url!r} -> missing {target.relative_to(root)}")

    if not root.is_dir() or not html_files:
        return ["Missing rendered site / no HTML files"], 0, 0
    papers = set()
    research_links = set()
    for page in html_files:
        relative = page.relative_to(root).as_posix()
        parser = Page()
        parser.feed(page.read_text(encoding="utf-8", errors="replace"))
        context = urljoin(BASE, relative)
        if parser.base:
            context = urljoin(context, parser.base)
        for kind, url in parser.links:
            check(relative, context, url, kind)
            if relative == "research.html" and kind == "a[href]":
                research_links.add(urljoin(context, url))
        if page.parent in (root / "publications", root / "working-papers"):
            papers.add(relative)
            required = {"citation_title", "citation_author", "citation_publication_date",
                        "description"}
            if "citation_journal_title" in parser.meta:
                required.update({"citation_volume", "citation_doi"})
            for field in sorted(required.difference(parser.meta)):
                errors.add(f"{relative}: missing {field}")
            if not parser.has_abstract:
                errors.add(f"{relative}: missing abstract")
            for doi in parser.meta.get("citation_doi", []):
                if ("a[href]", "https://doi.org/" + doi) not in parser.links:
                    errors.add(f"{relative}: missing article link for DOI {doi}")

    for paper in papers:
        if urljoin(BASE, paper) not in research_links:
            errors.add(f"{paper}: missing link from Research")
    print(f"Checked {len(papers)} research pages for abstracts, metadata and links.")

    sitemap = root / "sitemap.xml"
    try:
        locations = ET.parse(sitemap).findall(".//{*}loc")
        if not locations:
            errors.add("sitemap.xml has no URL entries")
        for loc in locations:
            url = (loc.text or "").strip()
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.hostname != "stephanegonzalez.eu":
                errors.add(f"sitemap.xml: non-canonical or invalid URL {url!r}")
            else:
                check("sitemap.xml", BASE, url, "loc")
    except (OSError, ET.ParseError) as exc:
        errors.add(f"sitemap.xml: {exc}")

    # Quarto requests this JSON from categorized pages at runtime.
    try:
        if not isinstance(json.loads((root / "listings.json").read_text(
                encoding="utf-8")), list):
            errors.add("listings.json: expected a JSON array")
    except (OSError, ValueError) as exc:
        errors.add(f"listings.json: {exc}")

    for relative in PROTECTED:
        check("protected URLs", BASE, relative, "required")
    # Check that both legacy pages redirect even without JavaScript.
    for alias in PROTECTED[:2]:
        path = root / alias
        if path.is_file():
            html = path.read_text(encoding="utf-8", errors="replace")
            if ('http-equiv="refresh" content="0; url=/book-logic-and-sets.html"' not in html
                    or 'rel="canonical" href="https://stephanegonzalez.eu/book-logic-and-sets.html"' not in html):
                errors.add(f"{alias}: missing immediate HTML redirect or canonical target")

    for path in root.rglob("*.pdf"):
        with path.open("rb") as stream:
            if not stream.read(5).startswith(b"%PDF-"):
                errors.add(f"{path.relative_to(root)}: invalid PDF signature")

    # The portrait sources are created dynamically by JavaScript, not HTML.
    layout = root / "assets/js/site-layout.js"
    if layout.is_file():
        for path in re.findall(r"['\"](/?assets/img/portraits/[^'\"]+)['\"]",
                               layout.read_text(encoding="utf-8")):
            if not path.startswith("/"):
                errors.add(f"site-layout.js: portrait source must be root-relative: {path}")
            check("site-layout.js", BASE, path, "portrait")
    else:
        errors.add("assets/js/site-layout.js missing")

    return sorted(errors), len(html_files), len(checked)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="Quarto output directory")
    args = parser.parse_args()
    errors, pages, targets = check_site(args.site)
    print(f"Checked {pages} HTML files and {targets} unique internal targets.")
    if errors:
        print(f"FAILED: {len(errors)} issue(s)", file=sys.stderr)
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("OK: internal links, sitemap, PDFs and protected legacy URLs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
