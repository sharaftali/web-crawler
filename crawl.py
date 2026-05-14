#!/usr/bin/env python3
"""
Crawl4AI test script — crawl a website and save extracted content as .md files.

Uses the production crawl_website_stream() from app/utils/website_scraper.py.
No Pinecone, no embeddings, no LLM, no database required.

Usage (inside Docker container):
    docker exec meichat-backend uv run python /app/scripts/test_crawl.py https://example.com
    docker exec meichat-backend uv run python /app/scripts/test_crawl.py https://example.com --max-depth 3 --max-pages 20

Usage (local, inside backend/ with uv):
    uv run python scripts/test_crawl.py https://example.com
    uv run python scripts/test_crawl.py https://example.com --max-depth 3 --max-pages 20 --output ./out

File naming:
    Each saved page becomes:  {domain}_{url_path_slug}.md
    A summary of all pages:   _summary.md
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

# Make `app.*` importable when running from scripts/ or /app/scripts/
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.website_scraper import crawl_website_stream  # noqa: E402


def _slugify_url(url: str, max_len: int = 80) -> str:
    parsed = urlparse(url)
    domain = parsed.netloc.replace("www.", "")
    path_slug = parsed.path.strip("/").replace("/", "_") or "home"
    if len(path_slug) > max_len:
        path_slug = path_slug[:max_len]
    return f"{domain}_{path_slug}"


def _norm_url(url: str) -> str:
    try:
        p = urlparse(url)
        return p._replace(
            scheme=p.scheme.lower(),
            netloc=p.netloc.lower(),
            path=p.path.rstrip("/") or "/",
        ).geturl()
    except Exception:
        return url.rstrip("/")


async def crawl(url: str, max_depth: int, max_pages: int, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n→ Crawling: {url}")
    print(f"  max_depth={max_depth}  max_pages={max_pages}")
    print(f"  output: {output_dir.resolve()}\n")

    start_time = time.perf_counter()
    pages_saved = 0
    seen: set[str] = set()
    summary_rows: list[str] = []

    async for page in crawl_website_stream(url, max_depth=max_depth, max_pages=max_pages):
        if pages_saved >= max_pages:
            break

        norm = _norm_url(page["url"])
        if norm in seen:
            continue
        seen.add(norm)

        slug = _slugify_url(page["url"])
        out_path = output_dir / f"{slug}.md"
        suffix = 1
        while out_path.exists():
            out_path = output_dir / f"{slug}_{suffix}.md"
            suffix += 1

        out_path.write_text(
            f"# {page['url']}\n\n> depth: {page['depth']}\n\n---\n\n{page['content']}\n",
            encoding="utf-8",
        )

        pages_saved += 1
        print(
            f"  [{pages_saved}/{max_pages}]  depth={page['depth']}  {page['url']}"
            f"  ({len(page['content']):,} chars)  → {out_path.name}"
        )
        summary_rows.append(
            f"- [x] depth={page['depth']}  {len(page['content']):,} chars"
            f"  `{out_path.name}`  {page['url']}"
        )

    elapsed = time.perf_counter() - start_time

    summary_path = output_dir / "_summary.md"
    summary_path.write_text(
        f"# Crawl summary\n\n"
        f"- **Root URL:** {url}\n"
        f"- **max_depth:** {max_depth}  **max_pages:** {max_pages}\n"
        f"- **Pages saved:** {pages_saved}\n"
        f"- **Elapsed:** {elapsed:.1f}s\n\n"
        "## Pages\n\n" + "\n".join(summary_rows) + "\n",
        encoding="utf-8",
    )

    print(f"\n✓ Done in {elapsed:.1f}s — {pages_saved} pages saved")
    print(f"  Summary → {summary_path.resolve()}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Crawl a website using the production crawl_website_stream() and save pages as .md files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("url", help="Root URL to crawl (e.g. https://example.com)")
    parser.add_argument(
        "--max-depth", type=int, default=10, metavar="N",
        help="BFS crawl depth (default: 10)",
    )
    parser.add_argument(
        "--max-pages", type=int, default=1000, metavar="N",
        help="Maximum pages to save (default: 1000)",
    )
    parser.add_argument(
        "--output", default="./crawl_output/meissasoft", metavar="DIR",
        help="Output directory (default: ./crawl_output)",
    )
    args = parser.parse_args()

    asyncio.run(crawl(
        url=args.url,
        max_depth=args.max_depth,
        max_pages=args.max_pages,
        output_dir=Path(args.output),
    ))


if __name__ == "__main__":
    main()
