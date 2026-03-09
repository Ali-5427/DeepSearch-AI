import asyncio
import json
import os
from datetime import datetime
from typing import Any, Dict
from urllib.parse import urlparse

try:
    from crawl4ai import AsyncWebCrawler
    CRAWL4AI_AVAILABLE = True
except ImportError:
    CRAWL4AI_AVAILABLE = False

import httpx


def load_blacklist() -> list:
    """Load blacklisted domains from memory/blacklist.json."""
    blacklist_path = os.path.join(os.path.dirname(__file__), "../../memory/blacklist.json")
    try:
        with open(os.path.abspath(blacklist_path), "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def get_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""


async def scrape_with_crawl4ai(url: str) -> str:
    """Scrape URL using crawl4ai and return markdown content."""
    async with AsyncWebCrawler(verbose=False) as crawler:
        result = await crawler.arun(url=url, timeout=30)
        if result.success and result.markdown:
            return result.markdown[:8000]  # Limit content size
        return ""


async def scrape_with_httpx(url: str) -> str:
    """Fallback scraper using httpx."""
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        response = await client.get(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; ResearchBot/1.0)"
        })
        response.raise_for_status()
        text = response.text
        # Basic HTML stripping
        import re
        text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = re.sub(r'\s+', ' ', text).strip()
        return text[:8000]


async def scrape_url(url: str) -> tuple[str, str]:
    """Scrape a single URL, returns (content, error)."""
    if CRAWL4AI_AVAILABLE:
        try:
            content = await scrape_with_crawl4ai(url)
            if content:
                return content, ""
        except Exception as e:
            pass  # Fall through to httpx fallback

    try:
        content = await scrape_with_httpx(url)
        return content, ""
    except httpx.HTTPStatusError as e:
        return "", f"HTTP {e.response.status_code}: {url}"
    except httpx.TimeoutException:
        return "", f"Timeout: {url}"
    except Exception as e:
        return "", f"Error scraping {url}: {str(e)[:100]}"


async def scrape_all_urls(urls: list, blacklist: list, existing_urls: set) -> tuple[list, list, list]:
    """Scrape all URLs concurrently."""
    scraped_content = []
    errors = []
    logs = []

    # Limit concurrent scraping
    semaphore = asyncio.Semaphore(5)

    async def scrape_with_semaphore(url: str):
        domain = get_domain(url)
        if any(bl_domain in domain for bl_domain in blacklist):
            return

        # Skip already scraped
        if url in existing_urls:
            return

        async with semaphore:
            content, error = await scrape_url(url)
            if error:
                errors.append({
                    "timestamp": datetime.utcnow().isoformat(),
                    "node": "scraper",
                    "error": error,
                    "type": "scrape_error",
                    "url": url
                })
                logs.append({
                    "timestamp": datetime.utcnow().isoformat(),
                    "node": "scraper",
                    "message": f"Failed to scrape: {url[:60]} — {error[:50]}",
                    "type": "error"
                })
            elif content and len(content.strip()) > 100:
                scraped_content.append({
                    "url": url,
                    "domain": domain,
                    "content": content,
                    "word_count": len(content.split()),
                    "timestamp": datetime.utcnow().isoformat()
                })
                logs.append({
                    "timestamp": datetime.utcnow().isoformat(),
                    "node": "scraper",
                    "message": f"Scraped: {url[:60]} ({len(content.split())} words)",
                    "type": "success"
                })

    tasks = [scrape_with_semaphore(url) for url in urls]
    await asyncio.gather(*tasks)

    return scraped_content, errors, logs


def scraper_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Takes urls_found from state, uses crawl4ai to scrape each URL."""
    logs = list(state.get("logs", []))
    errors = list(state.get("errors", []))

    urls_to_scrape = state.get("urls_found", [])

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "scraper",
        "message": f"Starting scrape of {len(urls_to_scrape)} URLs",
        "type": "info"
    })

    blacklist = load_blacklist()

    # Track already-scraped URLs
    existing_scraped = state.get("scraped_content", [])
    already_scraped_urls = {item["url"] for item in existing_scraped}

    # Run async scraping
    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        new_content, new_errors, scrape_logs = loop.run_until_complete(
            scrape_all_urls(urls_to_scrape, blacklist, already_scraped_urls)
        )
        loop.close()
    except Exception as e:
        new_content = []
        new_errors = [{
            "timestamp": datetime.utcnow().isoformat(),
            "node": "scraper",
            "error": f"Scraper async error: {str(e)}",
            "type": "critical_error"
        }]
        scrape_logs = []

    all_content = existing_scraped + new_content
    all_errors = errors + new_errors
    all_logs = logs + scrape_logs

    all_logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "scraper",
        "message": f"Scraping complete. {len(new_content)} pages scraped, {len(new_errors)} errors",
        "type": "success" if new_content else "warn"
    })

    return {
        **state,
        "scraped_content": all_content,
        "status": "scraped",
        "logs": all_logs,
        "errors": all_errors
    }
