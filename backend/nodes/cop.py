from datetime import datetime
from typing import Any, Dict


def cop_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Traffic Cop: evaluates state and updates routing decision in state."""
    logs = list(state.get("logs", []))

    confidence = state.get("confidence", 0.0)
    loop_count = state.get("loop_count", 0)
    verified_sources = state.get("verified_sources", [])
    errors = state.get("errors", [])

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "cop",
        "message": f"Evaluating state — confidence: {confidence:.2f}, verified: {len(verified_sources)}, loops: {loop_count}, errors: {len(errors)}",
        "type": "info"
    })

    # Determine routing
    if loop_count > 5:
        decision = "reporter"
        reason = f"Force complete: loop limit exceeded ({loop_count} loops)"
    elif errors and loop_count <= 5:
        decision = "corrector"
        reason = f"Routing to corrector: {len(errors)} errors need fixing"
    elif confidence >= 0.85 and len(verified_sources) > 2:
        decision = "reporter"
        reason = f"Conditions met: confidence={confidence:.2f}, verified sources={len(verified_sources)}"
    elif confidence < 0.85 and loop_count < 5:
        decision = "searcher"
        reason = f"Need more data: confidence={confidence:.2f} < 0.85, retrying search (loop {loop_count + 1})"
    else:
        decision = "reporter"
        reason = f"Default: proceeding to report with available data"

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "cop",
        "message": f"Decision: {decision.upper()} — {reason}",
        "type": "success" if decision == "reporter" else "warn"
    })

    return {
        **state,
        "loop_count": loop_count + 1,
        "status": f"routing_to_{decision}",
        "logs": logs,
        "_routing_decision": decision
    }


def cop_router(state: Dict[str, Any]) -> str:
    """Returns the routing decision for LangGraph conditional edges."""
    return state.get("_routing_decision", "reporter")
