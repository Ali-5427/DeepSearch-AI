from datetime import datetime
from typing import Any, Dict

from duckduckgo_search import DDGS


def corrector_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Reads state.errors, finds alternative URLs for broken links."""
    logs = list(state.get("logs", []))
    errors = list(state.get("errors", []))
    fixes = list(state.get("fixes", []))
    urls_found = list(state.get("urls_found", []))
    query = state.get("query", "")

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "corrector",
        "message": f"Correcting {len(errors)} errors",
        "type": "info"
    })

    scrape_errors = [e for e in errors if e.get("type") in ("scrape_error", "search_error")]
    other_errors = [e for e in errors if e.get("type") not in ("scrape_error", "search_error")]

    ddgs = DDGS()

    for error in scrape_errors:
        url = error.get("url", "")
        sub_task = error.get("sub_task", query)

        # Search for alternative sources
        alternative_query = f'{sub_task} site:gov OR site:edu'
        try:
            results = ddgs.text(alternative_query, max_results=5)
            new_urls = []
            for result in results:
                alt_url = result.get("href", "")
                if alt_url and alt_url not in urls_found:
                    new_urls.append(alt_url)
                    urls_found.append(alt_url)

            if new_urls:
                fix = {
                    "timestamp": datetime.utcnow().isoformat(),
                    "original_error": error.get("error", ""),
                    "original_url": url,
                    "alternative_urls": new_urls,
                    "node": "corrector"
                }
                fixes.append(fix)
                logs.append({
                    "timestamp": datetime.utcnow().isoformat(),
                    "node": "corrector",
                    "message": f"Found {len(new_urls)} alternatives for: {url[:50]}",
                    "type": "success"
                })
            else:
                logs.append({
                    "timestamp": datetime.utcnow().isoformat(),
                    "node": "corrector",
                    "message": f"No alternatives found for: {url[:50]}",
                    "type": "warn"
                })

        except Exception as e:
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "corrector",
                "message": f"Correction search failed: {str(e)[:50]}",
                "type": "error"
            })

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "corrector",
        "message": f"Correction complete. Applied {len(fixes)} fixes, added {len(urls_found) - len(state.get('urls_found', []))} new URLs",
        "type": "success"
    })

    # Clear processed errors (keep non-scrape errors)
    return {
        **state,
        "errors": other_errors,
        "fixes": fixes,
        "urls_found": urls_found,
        "status": "corrected",
        "logs": logs
    }
