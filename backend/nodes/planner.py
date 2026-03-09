import json
import re
from datetime import datetime
from typing import Any, Dict

import ollama


def planner_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Takes query from state, calls Ollama Qwen model, returns 4-6 specific search sub-tasks."""
    logs = list(state.get("logs", []))
    errors = list(state.get("errors", []))

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "planner",
        "message": f"Planning research strategy for query: {state['query'][:80]}...",
        "type": "info"
    })

    try:
        prompt = f"""You are a research planning assistant. Break down the following research query into 4-6 specific, targeted search sub-tasks.

Query: {state['query']}
Research Niche: {state.get('niche', 'General')}

Return ONLY a JSON array of strings, each string being a specific search query. Example format:
["search query 1", "search query 2", "search query 3", "search query 4"]

Make each sub-task specific and distinct. Focus on different aspects of the main query. Do not include any explanation, just the JSON array."""

        response = ollama.chat(
            model="qwen2.5-coder:14b",
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.3, "num_predict": 512}
        )

        content = response["message"]["content"].strip()

        # Extract JSON array from response
        json_match = re.search(r'\[.*?\]', content, re.DOTALL)
        if json_match:
            sub_tasks = json.loads(json_match.group())
        else:
            # Fallback: split by newlines and clean up
            lines = [line.strip().strip('"-,') for line in content.split('\n') if line.strip()]
            sub_tasks = [line for line in lines if len(line) > 5][:6]

        # Ensure we have between 4-6 tasks
        if len(sub_tasks) < 4:
            query = state["query"]
            sub_tasks = [
                f"{query} overview",
                f"{query} research findings",
                f"{query} expert analysis",
                f"{query} recent developments",
                f"{query} statistics data",
            ]

        sub_tasks = sub_tasks[:6]

        logs.append({
            "timestamp": datetime.utcnow().isoformat(),
            "node": "planner",
            "message": f"Generated {len(sub_tasks)} search sub-tasks successfully",
            "type": "success"
        })

        return {
            **state,
            "sub_tasks": sub_tasks,
            "status": "planned",
            "logs": logs,
            "errors": errors
        }

    except Exception as e:
        error_msg = f"Planner error: {str(e)}"
        errors.append({
            "timestamp": datetime.utcnow().isoformat(),
            "node": "planner",
            "error": error_msg,
            "type": "ollama_error"
        })
        logs.append({
            "timestamp": datetime.utcnow().isoformat(),
            "node": "planner",
            "message": f"Ollama unavailable, using fallback planning: {str(e)[:50]}",
            "type": "warn"
        })

        # Fallback sub-tasks without Ollama
        query = state["query"]
        niche = state.get("niche", "General")
        sub_tasks = [
            f"{query} {niche} overview",
            f"{query} research evidence",
            f"{query} expert opinion",
            f"{query} latest findings",
            f"{query} statistics",
        ]

        return {
            **state,
            "sub_tasks": sub_tasks,
            "status": "planned_fallback",
            "logs": logs,
            "errors": errors
        }
