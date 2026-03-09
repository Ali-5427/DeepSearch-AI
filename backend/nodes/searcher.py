import json
import os
from datetime import datetime
from typing import Any, Dict
from urllib.parse import urlparse

from duckduckgo_search import DDGS


def load_blacklist() -> list:
    """Load blacklisted domains from memory/blacklist.json."""
    blacklist_path = os.path.join(os.path.dirname(__file__), "../../memory/blacklist.json")
    try:
        with open(os.path.abspath(blacklist_path), "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def get_domain(url: str) -> str:
    """Extract domain from URL."""
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""


def searcher_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Takes sub_tasks from state, runs DuckDuckGo search, collects top 10 URLs per sub-task."""
    logs = list(state.get("logs", []))
    errors = list(state.get("errors", []))
    existing_urls = set(state.get("urls_found", []))

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "searcher",
        "message": f"Starting search for {len(state.get('sub_tasks', []))} sub-tasks",
        "type": "info"
    })

    blacklist = load_blacklist()
    new_urls = []

    ddgs = DDGS()

    for sub_task in state.get("sub_tasks", []):
        try:
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "searcher",
                "message": f"Searching: {sub_task[:60]}",
                "type": "info"
            })

            results = ddgs.text(sub_task, max_results=10)

            task_urls = []
            for result in results:
                url = result.get("href", "")
                if not url:
                    continue

                domain = get_domain(url)

                # Skip if already found
                if url in existing_urls:
                    continue

                # Skip if domain is blacklisted
                if any(bl_domain in domain for bl_domain in blacklist):
                    logs.append({
                        "timestamp": datetime.utcnow().isoformat(),
                        "node": "searcher",
                        "message": f"Skipped blacklisted domain: {domain}",
                        "type": "warn"
                    })
                    continue

                task_urls.append(url)
                existing_urls.add(url)

            new_urls.extend(task_urls)

            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "searcher",
                "message": f"Found {len(task_urls)} new URLs for: {sub_task[:40]}",
                "type": "success"
            })

        except Exception as e:
            error_msg = f"Search error for '{sub_task[:40]}': {str(e)}"
            errors.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "searcher",
                "error": error_msg,
                "type": "search_error",
                "sub_task": sub_task
            })
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "searcher",
                "message": f"Search failed for sub-task: {str(e)[:50]}",
                "type": "error"
            })

    all_urls = list(state.get("urls_found", [])) + new_urls

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "searcher",
        "message": f"Search complete. Total unique URLs: {len(all_urls)}",
        "type": "success"
    })

    return {
        **state,
        "urls_found": all_urls,
        "status": "searched",
        "logs": logs,
        "errors": errors
    }
