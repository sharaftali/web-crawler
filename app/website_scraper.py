"""
Website Content Extraction Utility
===================================
Uses Crawl4AI for fast, local HTML-based content extraction.
Single-page mode is used by the existing document pipeline.
Multi-page mode is used by the background crawl job pipeline.
"""

from typing import AsyncIterator, List, TypedDict
from urllib.parse import urlparse

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig
from crawl4ai.content_filter_strategy import PruningContentFilter
from crawl4ai.deep_crawling import BFSDeepCrawlStrategy
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

from app.config import (
    CRAWL4AI_DELAY,
    CRAWL4AI_MAX_DEPTH,
    CRAWL4AI_MAX_PAGES,
    CRAWL4AI_RESPECT_ROBOTS,
    CRAWL4AI_SAME_DOMAIN,
    CRAWL4AI_TIMEOUT,
)

# LangSmith tracing (optional)
try:
    from langsmith import traceable
    LANGSMITH_AVAILABLE = True
except ImportError:
    LANGSMITH_AVAILABLE = False
    traceable = lambda **kwargs: lambda func: func  # noqa: E731


def _browser_config() -> BrowserConfig:
    return BrowserConfig(headless=True, text_mode=True)


def _single_page_run_config() -> CrawlerRunConfig:
    return CrawlerRunConfig(
        markdown_generator=DefaultMarkdownGenerator(
            content_filter=PruningContentFilter(threshold=0.48, threshold_type="fixed")
        ),
        check_robots_txt=CRAWL4AI_RESPECT_ROBOTS,
        page_timeout=CRAWL4AI_TIMEOUT * 1000,  # milliseconds
    )


def _deep_crawl_run_config(
    max_depth: int,
    max_pages: int,
    same_domain: bool = CRAWL4AI_SAME_DOMAIN,
    respect_robots: bool = CRAWL4AI_RESPECT_ROBOTS,
) -> CrawlerRunConfig:
    return CrawlerRunConfig(
        deep_crawl_strategy=BFSDeepCrawlStrategy(
            max_depth=max_depth,
            max_pages=max_pages,
            include_external=not same_domain,
        ),
        markdown_generator=DefaultMarkdownGenerator(
            content_filter=PruningContentFilter(threshold=0.48, threshold_type="fixed")
        ),
        check_robots_txt=respect_robots,
        page_timeout=CRAWL4AI_TIMEOUT * 1000,
        delay_before_return_html=CRAWL4AI_DELAY,
    )


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(f"Invalid URL: {url}")
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"URL scheme must be http or https, got: {parsed.scheme}")


class PageResult(TypedDict):
    url: str
    content: str
    depth: int


@traceable(name="scrape_website", tags=["website_scraper", "crawl4ai", "single_page"])
async def scrape_website(url: str) -> str:
    """
    Extract clean text content from a single URL using Crawl4AI.

    Returns the filtered markdown content ready for chunking and embedding.
    Raises ValueError if the URL is invalid or no content can be extracted.
    """
    _validate_url(url)

    async with AsyncWebCrawler(config=_browser_config()) as crawler:
        result = await crawler.arun(url, config=_single_page_run_config())

    # Handle Crawl4AI API change (>=0.5.0)
    if hasattr(result, 'markdown') and hasattr(result.markdown, 'fit_markdown'):
        content = result.markdown.fit_markdown or ""
    else:
        content = getattr(result, 'fit_markdown', getattr(result, 'markdown', "")) or ""
    content = content.strip()

    if not content or len(content) < 50:
        raise ValueError(
            f"Insufficient content extracted from URL: {url}. "
            "The page may require authentication, be empty, or block automated access."
        )

    return content


async def crawl_website_stream(
    url: str,
    max_depth: int = CRAWL4AI_MAX_DEPTH,
    max_pages: int = CRAWL4AI_MAX_PAGES,
    same_domain: bool = CRAWL4AI_SAME_DOMAIN,
    respect_robots: bool = CRAWL4AI_RESPECT_ROBOTS,
) -> AsyncIterator[PageResult]:
    """
    Stream-crawl a website, yielding one PageResult per page as it is processed.

    Unlike crawl_website(), this is an async generator — callers get each page
    immediately as Crawl4AI finishes it, enabling real-time progress updates.
    Requires Crawl4AI >= 0.5.0 with stream=True support.
    """
    _validate_url(url)

    run_config = CrawlerRunConfig(
        deep_crawl_strategy=BFSDeepCrawlStrategy(
            max_depth=max_depth,
            # BFS breaks *before* yielding the page that hits the limit, so the
            # caller receives max_pages-1 results. Pass +1 here and let the caller
            # enforce the real cap via its own pages_stored >= max_pages guard.
            max_pages=max_pages + 1,
            include_external=not same_domain,
        ),
        markdown_generator=DefaultMarkdownGenerator(
            content_filter=PruningContentFilter(threshold=0.48, threshold_type="fixed")
        ),
        check_robots_txt=respect_robots,
        page_timeout=CRAWL4AI_TIMEOUT * 1000,
        delay_before_return_html=CRAWL4AI_DELAY,
        stream=True,
    )

    async with AsyncWebCrawler(config=_browser_config()) as crawler:
        result = await crawler.arun(url, config=run_config)
        async for r in result:
            if hasattr(r, 'markdown') and hasattr(r.markdown, 'fit_markdown'):
                content = r.markdown.fit_markdown or ""
            else:
                content = getattr(r, 'fit_markdown', getattr(r, 'markdown', "")) or ""
            content = content.strip()
            if not content or len(content) < 50:
                continue
            yield PageResult(
                url=r.url,
                content=content,
                depth=r.metadata.get("depth", 0) if r.metadata else 0,
            )


@traceable(name="crawl_website", tags=["website_scraper", "crawl4ai", "deep_crawl"])
async def crawl_website(
    url: str,
    max_depth: int = CRAWL4AI_MAX_DEPTH,
    max_pages: int = CRAWL4AI_MAX_PAGES,
    same_domain: bool = CRAWL4AI_SAME_DOMAIN,
    respect_robots: bool = CRAWL4AI_RESPECT_ROBOTS,
) -> List[PageResult]:
    """
    Recursively crawl a website and return content for each discovered page.

    Uses BFS strategy so shallow pages are processed first.
    Only follows internal (same-domain) links when same_domain is True.

    Returns a list of PageResult dicts: {url, content, depth}.
    Pages with insufficient content are silently skipped.
    """
    _validate_url(url)

    async with AsyncWebCrawler(config=_browser_config()) as crawler:
        raw_results = await crawler.arun(
            url, config=_deep_crawl_run_config(max_depth, max_pages, same_domain, respect_robots)
        )

    if not isinstance(raw_results, list):
        raw_results = [raw_results]

    pages: List[PageResult] = []
    for r in raw_results:
        # Handle Crawl4AI API change (>=0.5.0)
        if hasattr(r, 'markdown') and hasattr(r.markdown, 'fit_markdown'):
            content = r.markdown.fit_markdown or ""
        else:
            content = getattr(r, 'fit_markdown', getattr(r, 'markdown', "")) or ""
        content = content.strip()
        
        if not content or len(content) < 50:
            continue
        pages.append(
            PageResult(
                url=r.url,
                content=content,
                depth=r.metadata.get("depth", 0) if r.metadata else 0,
            )
        )

    return pages
