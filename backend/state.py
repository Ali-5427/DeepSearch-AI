from typing import TypedDict, List, Dict, Any, Optional


class AgentState(TypedDict):
    session_id: str
    query: str
    niche: str
    sub_tasks: List[str]
    urls_found: List[str]
    scraped_content: List[Dict[str, Any]]
    verified_sources: List[Dict[str, Any]]
    rejected_sources: List[Dict[str, Any]]
    confidence: float
    loop_count: int
    errors: List[Dict[str, Any]]
    fixes: List[Dict[str, Any]]
    report: str
    status: str
    logs: List[Dict[str, Any]]
