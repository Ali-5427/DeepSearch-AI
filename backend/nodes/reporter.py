import os
import re
from datetime import datetime
from typing import Any, Dict

import google.generativeai as genai


CONTINUATION_PROMPT = (
    "Continue the report exactly from where you stopped, "
    "do not repeat anything, just continue seamlessly."
)


def _is_complete(text: str) -> bool:
    """
    Heuristic: report is complete if it contains a Conclusion section
    AND the last non-empty line does not look like a mid-sentence cut.
    """
    has_conclusion = bool(re.search(r"##\s*Conclusion", text, re.IGNORECASE))
    if not has_conclusion:
        return False

    # Check that the text after ## Conclusion has actual content
    conclusion_match = re.search(r"##\s*Conclusion(.+)", text, re.IGNORECASE | re.DOTALL)
    if conclusion_match:
        conclusion_body = conclusion_match.group(1).strip()
        if len(conclusion_body) < 40:
            return False  # Section header present but body cut off

    # Check last sentence ends naturally (period, !, ?)
    last_line = text.rstrip().split("\n")[-1].strip()
    if last_line and last_line[-1] not in ".!?)\"'":
        return False

    return True


def reporter_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Takes verified_sources, generates comprehensive report using Google Gemini API."""
    logs = list(state.get("logs", []))
    errors = list(state.get("errors", []))
    verified_sources = state.get("verified_sources", [])
    query = state.get("query", "")
    niche = state.get("niche", "General")
    confidence = state.get("confidence", 0.0)

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "reporter",
        "message": f"Generating report from {len(verified_sources)} verified sources via Gemini",
        "type": "info"
    })

    # Build source summaries (top 15 sources)
    source_summaries = []
    for i, source in enumerate(verified_sources[:15], 1):
        content_preview = source.get("content", "")[:1500]
        source_summaries.append(
            f"Source {i}:\n"
            f"  URL: {source.get('url', 'Unknown')}\n"
            f"  Domain: {source.get('domain', 'Unknown')}\n"
            f"  Credibility Score: {source.get('score', 0)}/100\n"
            f"  Content:\n{content_preview}\n"
        )

    sources_text = "\n---\n".join(source_summaries)

    # Build the sources listing block for the report template
    sources_listing = "\n".join(
        f"{i}. **{s.get('url', 'Unknown')}** — Credibility: {s.get('score', 0)}/100 ({s.get('domain', '')})"
        for i, s in enumerate(verified_sources[:15], 1)
    )

    initial_prompt = f"""You are an expert research analyst specialising in {niche}. \
Synthesise the verified sources below into a comprehensive, well-structured research report. \
Write in a professional, authoritative tone using markdown. \
Cite sources inline by number e.g. [1], [2].

Research Query: {query}
Research Niche: {niche}
Overall Confidence: {confidence:.0%}
Verified Sources Available: {len(verified_sources)}

VERIFIED SOURCES:
{sources_text}

Produce the full report using EXACTLY this structure (do not skip any section):

# [Descriptive title derived from the query]

## Executive Summary
[2-3 solid paragraphs summarising the most important findings]

## Key Findings

### Finding 1: [title]
[detailed analysis with inline citations]

### Finding 2: [title]
[detailed analysis with inline citations]

### Finding 3: [title]
[detailed analysis with inline citations]

### Finding 4: [title]
[detailed analysis with inline citations]

## Sources
{sources_listing}

## Conclusion
[A thorough concluding paragraph with synthesis and recommendations — this section MUST be present and complete.]

Be thorough. Include specific data points, statistics, and expert opinions drawn from the sources above."""

    full_report = ""

    try:
        api_key = os.environ.get("GOOGLE_API_KEY", "")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY environment variable is not set.")

        genai.configure(api_key=api_key)

        model = genai.GenerativeModel(
            model_name="gemini-2.0-flash",
            generation_config=genai.GenerationConfig(
                max_output_tokens=4000,
                temperature=0.4,
            ),
            system_instruction=(
                f"You are an expert research analyst specialising in {niche} research. "
                "Write comprehensive, professional reports in markdown. "
                "Always complete every section, especially the Conclusion."
            ),
        )

        # Start a chat session so we can continue seamlessly
        chat = model.start_chat(history=[])

        loop_count = 0
        max_loops = 6

        # --- First call ---
        logs.append({
            "timestamp": datetime.utcnow().isoformat(),
            "node": "reporter",
            "message": "Calling Gemini API — iteration 1",
            "type": "info"
        })

        response = chat.send_message(initial_prompt)
        chunk = response.text or ""
        full_report += chunk
        loop_count += 1

        # --- Continuation loop ---
        while loop_count < max_loops and not _is_complete(full_report):
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "reporter",
                "message": f"Report incomplete — continuing (iteration {loop_count + 1}/{max_loops})",
                "type": "warn"
            })

            response = chat.send_message(CONTINUATION_PROMPT)
            chunk = response.text or ""

            if not chunk.strip():
                logs.append({
                    "timestamp": datetime.utcnow().isoformat(),
                    "node": "reporter",
                    "message": "Gemini returned empty continuation — stopping loop",
                    "type": "warn"
                })
                break

            full_report += chunk
            loop_count += 1

        if _is_complete(full_report):
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "reporter",
                "message": f"Report complete after {loop_count} iteration(s). {len(full_report.split())} words.",
                "type": "success"
            })
        else:
            logs.append({
                "timestamp": datetime.utcnow().isoformat(),
                "node": "reporter",
                "message": f"Loop limit reached ({max_loops}). Storing best available report.",
                "type": "warn"
            })

        if not full_report.strip():
            full_report = generate_fallback_report(query, verified_sources, confidence)

    except ValueError as e:
        error_msg = str(e)
        errors.append({
            "timestamp": datetime.utcnow().isoformat(),
            "node": "reporter",
            "error": error_msg,
            "type": "config_error"
        })
        logs.append({
            "timestamp": datetime.utcnow().isoformat(),
            "node": "reporter",
            "message": error_msg,
            "type": "error"
        })
        full_report = generate_fallback_report(query, verified_sources, confidence)

    except Exception as e:
        error_msg = f"Gemini report generation error: {str(e)}"
        errors.append({
            "timestamp": datetime.utcnow().isoformat(),
            "node": "reporter",
            "error": error_msg,
            "type": "reporter_error"
        })
        logs.append({
            "timestamp": datetime.utcnow().isoformat(),
            "node": "reporter",
            "message": f"Error: {str(e)[:100]}",
            "type": "error"
        })
        full_report = generate_fallback_report(query, verified_sources, confidence)

    logs.append({
        "timestamp": datetime.utcnow().isoformat(),
        "node": "reporter",
        "message": f"Report stored in state. Total words: {len(full_report.split())}",
        "type": "success"
    })

    return {
        **state,
        "report": full_report,
        "status": "complete",
        "logs": logs,
        "errors": errors
    }


def generate_fallback_report(query: str, verified_sources: list, confidence: float) -> str:
    """Generate a structured fallback report when the Gemini API is unavailable."""
    lines = [
        f"# Research Report: {query}",
        "",
        "## Executive Summary",
        f"This report was compiled from {len(verified_sources)} verified sources "
        f"with an overall confidence score of {confidence:.0%}. "
        "AI-powered narrative synthesis was unavailable; the structured findings below "
        "are drawn directly from the verified source content.",
        "",
        "## Key Findings",
        ""
    ]

    for i, source in enumerate(verified_sources[:4], 1):
        domain = source.get("domain", "Unknown")
        score = source.get("score", 0)
        content = source.get("content", "")[:400].strip()
        lines.append(f"### Finding {i}: {domain}")
        lines.append(f"*Credibility Score: {score}/100*")
        lines.append("")
        lines.append(content + ("..." if len(source.get("content", "")) > 400 else ""))
        lines.append("")

    lines += [
        "## Sources",
        ""
    ]
    for i, source in enumerate(verified_sources, 1):
        lines.append(
            f"{i}. **{source.get('url', 'Unknown')}** — "
            f"Credibility: {source.get('score', 0)}/100 ({source.get('domain', '')})"
        )

    lines += [
        "",
        "## Conclusion",
        f"Research completed with {len(verified_sources)} verified sources at {confidence:.0%} confidence. "
        "To enable full AI-generated narrative reports, set the GOOGLE_API_KEY environment variable "
        "with a valid Google Gemini API key.",
        ""
    ]

    return "\n".join(lines)
