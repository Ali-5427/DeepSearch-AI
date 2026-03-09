import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from adaptive_learning.scorer import compute_quality


BASE_DIR = Path(__file__).parent.parent
DB_PATH = BASE_DIR / "memory" / "interactions.db"
OUTPUT_PATH = BASE_DIR / "data" / "training_data.jsonl"


def get_interactions_above_quality(min_quality: float, conn: sqlite3.Connection) -> List[Dict]:
    """Fetch interactions from SQLite above quality threshold."""
    cursor = conn.execute("""
        SELECT session_id, query, niche, agent_state_json, report,
               confidence, verified_sources_count, loop_count,
               user_rating, time_on_report, did_copy, did_export
        FROM interactions
        WHERE report IS NOT NULL AND report != ''
        ORDER BY created_at DESC
        LIMIT 2000
    """)

    rows = []
    for row in cursor.fetchall():
        try:
            agent_state = json.loads(row["agent_state_json"] or "{}")
            feedback = {
                "rating": row["user_rating"],
                "time_on_report": row["time_on_report"] or 0,
                "did_copy": bool(row["did_copy"]),
                "did_export": bool(row["did_export"])
            }

            quality = compute_quality(agent_state, feedback)

            if quality >= min_quality:
                rows.append({
                    "session_id": row["session_id"],
                    "query": row["query"],
                    "niche": row["niche"],
                    "agent_state": agent_state,
                    "report": row["report"],
                    "confidence": row["confidence"],
                    "quality": quality
                })
        except Exception:
            continue

    return rows


def build_planner_example(interaction: Dict) -> Dict:
    """Build a training example for the planner node."""
    query = interaction["query"]
    niche = interaction["niche"]
    state = interaction["agent_state"]
    sub_tasks = state.get("sub_tasks", [])

    if not sub_tasks:
        return None

    return {
        "system": "You are a research planning assistant. Break down research queries into specific, targeted search sub-tasks.",
        "instruction": f"Create 4-6 specific search sub-tasks for this research query.\nQuery: {query}\nNiche: {niche}",
        "response": json.dumps(sub_tasks)
    }


def build_verifier_example(interaction: Dict) -> Dict:
    """Build a training example for the verifier node."""
    query = interaction["query"]
    state = interaction["agent_state"]
    verified = state.get("verified_sources", [])
    rejected = state.get("rejected_sources", [])

    if not verified and not rejected:
        return None

    # Build example from a high-scoring verified source
    example_source = None
    for source in verified[:3]:
        if source.get("score", 0) > 70:
            example_source = source
            break

    if not example_source:
        return None

    content_preview = example_source.get("content", "")[:500]
    domain = example_source.get("domain", "")
    score = example_source.get("score", 0)

    return {
        "system": "You are a source credibility verifier. Score sources 0-100 based on domain credibility and content relevance.",
        "instruction": f"Score this source for the query: {query}\nDomain: {domain}\nContent: {content_preview}",
        "response": str(score)
    }


def build_reporter_example(interaction: Dict) -> Dict:
    """Build a training example for the reporter node."""
    query = interaction["query"]
    report = interaction["report"]
    state = interaction["agent_state"]
    verified_count = len(state.get("verified_sources", []))
    confidence = interaction["confidence"]

    if not report or len(report.split()) < 100:
        return None

    # Create abbreviated source summary
    sources_summary = f"{verified_count} verified sources with {confidence:.0%} confidence"

    return {
        "system": "You are an expert research report writer. Create comprehensive, well-structured research reports from verified sources.",
        "instruction": f"Write a research report for: {query}\nSources: {sources_summary}",
        "response": report[:3000]  # Limit for training examples
    }


def export_training_data(min_quality: float = 0.7) -> int:
    """
    Export training data from interactions above quality threshold.
    Writes to data/training_data.jsonl in Unsloth-compatible format.
    Returns count of examples written.
    """
    os.makedirs(str(OUTPUT_PATH.parent), exist_ok=True)

    if not DB_PATH.exists():
        print(f"Database not found at {DB_PATH}")
        return 0

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    try:
        interactions = get_interactions_above_quality(min_quality, conn)
        print(f"Found {len(interactions)} interactions above quality {min_quality}")

        examples = []
        for interaction in interactions:
            # Build three types of training examples per interaction
            planner_ex = build_planner_example(interaction)
            verifier_ex = build_verifier_example(interaction)
            reporter_ex = build_reporter_example(interaction)

            for ex in [planner_ex, verifier_ex, reporter_ex]:
                if ex:
                    examples.append(ex)

        # Write to JSONL
        with open(str(OUTPUT_PATH), "w") as f:
            for example in examples:
                f.write(json.dumps(example, ensure_ascii=False) + "\n")

        print(f"Exported {len(examples)} training examples to {OUTPUT_PATH}")
        return len(examples)

    finally:
        conn.close()


if __name__ == "__main__":
    count = export_training_data(min_quality=0.7)
    print(f"Done. Wrote {count} training examples.")
