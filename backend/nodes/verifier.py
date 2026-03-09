import json
import os
import re
from datetime import datetime
from typing import Any, Dict
from urllib.parse import urlparse

import ollama


FAKE_SIGNALS = [
    "miracle", "doctors hate", "secret cure", "they don't want you to know",
    "one weird trick", "big pharma", "cure cancer", "100% guaranteed",
    "conspiracy", "banned by", "suppressed truth", "natural cure discovered",
    "amazing discovery", "shocking truth"
]

DOMAIN_BASE_SCORES = {
    ".gov": 95,
    ".edu": 90,
    ".org": 65,
}

PEER_REVIEWED_DOMAINS = [
    "pubmed.ncbi.nlm.nih.gov", "scholar.google.com", "arxiv.org",
    "researchgate.net", "jstor.org", "springer.com", "nature.com",
    "science.org", "thelancet.com", "bmj.com", "nejm.org", "cell.com",
    "wiley.com", "tandfonline.com", "sagepub.com"
]

NEWS_DOMAINS = [
    "reuters.com", "apnews.com", "bbc.com", "nytimes.com", "washingtonpost.com",
    "theguardian.com", "npr.org", "economist.com", "bloomberg.com", "wsj.com",
    "ft.com", "cnn.com", "nbcnews.com", "cbsnews.com", "abcnews.go.com"
]


def get_domain_score(domain: str) -> int:
    """Get base credibility score for domain."""
    for peer_domain in PEER_REVIEWED_DOMAINS:
        if peer_domain in domain:
            return 85

    for news_domain in NEWS_DOMAINS:
        if news_domain in domain:
            return 70

    if domain.endswith(".gov"):
        return 95
    elif domain.endswith(".edu"):
        return 90
    elif domain.endswith(".org"):
        return 65

    return 20


def check_fake_signals(content: str) -> bool:
    """Check if content contains fake/manipulative signals."""
    content_lower = content.lower()
    for signal in FAKE_SIGNALS:
        if signal in content_lower:
            return True
    return False


def load_blacklist() -> list:
    blacklist_path = os.path.join(os.path.dirname(__file__), "../../memory/blacklist.json")
    try:
        with open(os.path.abspath(blacklist_path), "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_blacklist(blacklist: list):
    blacklist_path = os.path.join(os.path.dirname(__file__), "../../memory/blacklist.json")
    try:
        with open(os.path.abspath(blacklist_path), "w") as f:
            json.dump(blacklist, f, indent=2)
    except Exception:
        pass


def score_with_ollama(content: str, query: str, domain: str, base_score: int) -> int:
    """Use Ollama to score content relevance (0-30 points)."""
    try:
        prompt = f"""Score the relevance of this content to the research query on a scale of 0-30.
Query: {query}
Domain: {domain}
Content preview: {content[:500]}

Return ONLY a single integer between 0 and 30. No explanation."""

        response = ollama.chat(
            model="qwen2.5-coder:14b",
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.1, "num_predict": 10}
        )
        score_text = response["message"]["content"].strip()
        score_match = re.search(r'\d+', score_text)
        if score_match:
            return min(30, max(0, int(score_match.group())))
        return 15
    except Exception:
        # Fallback: keyword matching
        query_words = set(query.lower().split())
        content_lower = content.lower()
        matches = sum(1 for word in query_words if len(word) > 3 and word in content_lower)
        return min(30, matches * 5)


def verifier_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Takes scraped_content, scores each source, classifies as verified or rejected."""
    logs = list(state.get("logs", []))
    errors = list(state.get("errors", []))
    verified_sources = list(state.get("verified_sources", []))
    rejected_sources = list(state.get("rejected_sources", []))
    query = state.get("query", "")

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "verifier",
        "message": f"Verifying {len(state.get('scraped_content', []))} scraped sources",
        "type": "info"
    })

    blacklist = load_blacklist()
    new_blacklist_entries = list(blacklist)

    # Track already-verified URLs
    verified_urls = {s["url"] for s in verified_sources}
    rejected_urls = {s["url"] for s in rejected_sources}

    for source in state.get("scraped_content", []):
        url = source.get("url", "")
        domain = source.get("domain", "")
        content = source.get("content", "")

        # Skip already processed
        if url in verified_urls or url in rejected_urls:
            continue

        # Auto-reject if fake signals found
        if check_fake_signals(content):
            score = 5
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "verifier",
                "message": f"Auto-rejected (fake signals): {domain}",
                "type": "warn"
            })
        else:
            base_score = get_domain_score(domain)
            relevance_score = score_with_ollama(content, query, domain, base_score)
            score = min(100, base_score + relevance_score)

        scored_source = {
            **source,
            "score": score,
            "domain": domain
        }

        if score >= 60:
            verified_sources.append(scored_source)
            verified_urls.add(url)
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "verifier",
                "message": f"Verified (score {score}): {domain}",
                "type": "success"
            })
        else:
            rejected_sources.append(scored_source)
            rejected_urls.add(url)
            # Add domain to blacklist
            if domain and domain not in new_blacklist_entries:
                new_blacklist_entries.append(domain)
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "verifier",
                "message": f"Rejected (score {score}): {domain}",
                "type": "warn"
            })

    # Save updated blacklist
    save_blacklist(new_blacklist_entries)

    # Calculate confidence from top 5 verified sources
    if verified_sources:
        top_5_scores = sorted([s["score"] for s in verified_sources], reverse=True)[:5]
        confidence = sum(top_5_scores) / (len(top_5_scores) * 100)
    else:
        confidence = 0.0

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "verifier",
        "message": f"Verification complete. Verified: {len(verified_sources)}, Rejected: {len(rejected_sources)}, Confidence: {confidence:.2f}",
        "type": "success"
    })

    return {
        **state,
        "verified_sources": verified_sources,
        "rejected_sources": rejected_sources,
        "confidence": confidence,
        "status": "verified",
        "logs": logs,
        "errors": errors
    }
