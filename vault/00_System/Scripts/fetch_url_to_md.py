#!/usr/bin/env python3
"""
fetch_url_to_md.py — Fetch a web page URL and convert to Markdown.

Uses Python stdlib urllib (no external HTTP dependencies) + markitdown for HTML→MD.
Part of My_LLM_Wiki web ingest pipeline.

Usage:
    conda activate wiki-local
    python 00_System/Scripts/fetch_url_to_md.py --url "https://example.com/article"
"""
import argparse
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ARTICLES_DIR = PROJECT_ROOT / "03_Raw_Sources" / "Articles"


def slugify_url(url: str) -> str:
    """Extract a readable slug from a URL."""
    # Remove protocol
    slug = re.sub(r'^https?://', '', url)
    # Remove www.
    slug = re.sub(r'^www\.', '', slug)
    # Keep only alphanumeric, hyphens, underscores, slashes
    slug = re.sub(r'[^\w/-]', '_', slug)
    # Replace slashes with hyphens
    slug = slug.replace('/', '-')
    # Trim
    slug = slug.strip('_-')[:100]
    return slug


def fetch_url(url: str) -> str | None:
    """Fetch URL content as HTML string. Returns None on failure."""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }
    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=30) as resp:
            return resp.read().decode('utf-8', errors='replace')
    except HTTPError as e:
        print(f"  [ERROR] HTTP {e.code}: {url}")
        return None
    except URLError as e:
        print(f"  [ERROR] Connection failed: {e.reason}")
        return None


def convert_html_to_md(html: str) -> str | None:
    """Convert HTML string to Markdown via markitdown CLI."""
    with tempfile.NamedTemporaryFile(suffix='.html', mode='w', encoding='utf-8', delete=False) as f:
        f.write(html)
        html_path = f.name

    try:
        result = subprocess.run(
            ['markitdown', html_path],
            capture_output=True, text=True, timeout=60
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
        return None
    finally:
        Path(html_path).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="Fetch URL → Markdown")
    parser.add_argument('--url', required=True, help='URL to fetch')
    args = parser.parse_args()

    url = args.url.strip()
    slug = slugify_url(url)
    output_path = ARTICLES_DIR / f"{slug}.md"
    ARTICLES_DIR.mkdir(parents=True, exist_ok=True)

    # Skip if already fetched
    if output_path.exists():
        print(f"  [SKIP] Already exists: {output_path.name}")
        return

    print(f"  Fetching: {url}")
    html = fetch_url(url)
    if not html:
        sys.exit(1)

    print(f"  Converting ({len(html)} bytes HTML) ...")
    md = convert_html_to_md(html)
    if not md:
        print("  [ERROR] Markdown conversion produced empty output")
        sys.exit(1)

    # Write with frontmatter
    frontmatter = f"""---
source_url: {url}
fetch_date: {date.today()}
source_role: reading_aid
language: en
---

"""
    output_path.write_text(frontmatter + md, encoding='utf-8')
    print(f"  Saved: {output_path.name} ({len(md)} chars)")


if __name__ == '__main__':
    main()
