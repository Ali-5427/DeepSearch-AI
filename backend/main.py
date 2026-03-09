import asyncio
import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import aiofiles
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.state import AgentState
from adaptive_learning.collector import InteractionCollector

app = FastAPI(title="Deep Search Agent", version="1.0.0")

# Paths
BASE_DIR = Path(__file__).parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

# Mount static files
app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")

collector = InteractionCollector()

# Active WebSocket connections
active_connections: Dict[str, WebSocket] = {}


@app.get("/")
async def serve_index():
    """Serve the frontend index.html."""
    index_path = FRONTEND_DIR / "index.html"
    async with aiofiles.open(str(index_path), "r") as f:
        content = await f.read()
    return HTMLResponse(content=content)


@app.post("/feedback")
async def receive_feedback(data: dict):
    """Receive user feedback for a session."""
    try:
        session_id = data.get("session_id", "")
        rating = data.get("rating", 0)
        time_on_report = data.get("time_on_report", 0)
        did_copy = data.get("did_copy", False)
        did_export = data.get("did_export", False)

        collector.update_feedback(session_id, rating, time_on_report, did_copy, did_export)
        return JSONResponse({"status": "ok", "message": "Feedback recorded"})
    except Exception as e:
        return JSONResponse({"status": "error", "message": str(e)}, status_code=500)


async def stream_state_to_ws(websocket: WebSocket, state: AgentState, prev_log_count: int = 0):
    """Stream new log entries and state updates to WebSocket."""
    try:
        current_logs = state.get("logs", [])
        new_logs = current_logs[prev_log_count:]

        for log in new_logs:
            await websocket.send_json({
                "type": "log",
                "data": log
            })

        # Send verified sources
        verified = state.get("verified_sources", [])
        if verified:
            await websocket.send_json({
                "type": "source_found",
                "data": {
                    "count": len(verified),
                    "sources": [{"url": s["url"], "score": s.get("score", 0), "domain": s.get("domain", "")}
                               for s in verified[-3:]]  # Send last 3 new ones
                }
            })

        # Send confidence update
        confidence = state.get("confidence", 0.0)
        await websocket.send_json({
            "type": "confidence_update",
            "data": {
                "confidence": confidence,
                "verified_count": len(state.get("verified_sources", [])),
                "rejected_count": len(state.get("rejected_sources", [])),
                "urls_found": len(state.get("urls_found", [])),
                "loop_count": state.get("loop_count", 0),
                "status": state.get("status", "")
            }
        })

        return len(current_logs)
    except Exception:
        return prev_log_count


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """WebSocket endpoint for real-time agent communication."""
    await websocket.accept()
    active_connections[session_id] = websocket

    try:
        # Receive initial query and settings
        init_data = await websocket.receive_json()
        query = init_data.get("query", "")
        niche = init_data.get("niche", "General")
        settings = init_data.get("settings", {})
        model = settings.get("model", "qwen2.5-coder:14b")

        if not query:
            await websocket.send_json({
                "type": "error",
                "data": {"message": "No query provided"}
            })
            return

        await websocket.send_json({
            "type": "log",
            "data": {
                "timestamp": datetime.utcnow().isoformat(),
                "node": "init",
                "message": f"Starting research session {session_id[:8]}...",
                "type": "info"
            }
        })

        # Initialize state
        initial_state: AgentState = {
            "session_id": session_id,
            "query": query,
            "niche": niche,
            "sub_tasks": [],
            "urls_found": [],
            "scraped_content": [],
            "verified_sources": [],
            "rejected_sources": [],
            "confidence": 0.0,
            "loop_count": 0,
            "errors": [],
            "fixes": [],
            "report": "",
            "status": "starting",
            "logs": [{
                "timestamp": datetime.utcnow().isoformat(),
                "node": "init",
                "message": f"Research session initialized for query: {query[:80]}",
                "type": "info"
            }]
        }

        # Log session start
        collector.log_interaction(session_id, query, initial_state, "")

        # Import and run graph
        from backend.graph import graph

        prev_log_count = 1
        final_state = initial_state

        # Run the graph with streaming
        async def run_graph():
            nonlocal prev_log_count, final_state

            # Use thread pool to run sync LangGraph
            loop = asyncio.get_event_loop()

            def run_sync():
                states = []
                for state_update in graph.stream(initial_state):
                    states.append(state_update)
                return states

            # Stream graph execution
            stream_iter = await loop.run_in_executor(None, lambda: list(graph.stream(initial_state)))

            for state_chunk in stream_iter:
                # LangGraph streams {node_name: state} dicts
                for node_name, node_state in state_chunk.items():
                    if isinstance(node_state, dict):
                        final_state = {**final_state, **node_state}

                        # Stream logs and updates
                        prev_log_count = await stream_state_to_ws(
                            websocket, final_state, prev_log_count
                        )

                        # Send node activation
                        await websocket.send_json({
                            "type": "node_activated",
                            "data": {"node": node_name}
                        })

                        # Small delay to avoid overwhelming client
                        await asyncio.sleep(0.05)

            return final_state

        try:
            final_state = await asyncio.wait_for(run_graph(), timeout=300)
        except asyncio.TimeoutError:
            await websocket.send_json({
                "type": "error",
                "data": {"message": "Research timed out after 5 minutes"}
            })
            return

        # Send the complete report
        report = final_state.get("report", "")
        if report:
            # Stream report in chunks
            chunk_size = 500
            for i in range(0, len(report), chunk_size):
                chunk = report[i:i + chunk_size]
                await websocket.send_json({
                    "type": "report_chunk",
                    "data": {"chunk": chunk, "index": i // chunk_size}
                })
                await asyncio.sleep(0.02)

        # Send completion message
        await websocket.send_json({
            "type": "complete",
            "data": {
                "session_id": session_id,
                "confidence": final_state.get("confidence", 0.0),
                "verified_count": len(final_state.get("verified_sources", [])),
                "rejected_count": len(final_state.get("rejected_sources", [])),
                "urls_found": len(final_state.get("urls_found", [])),
                "loop_count": final_state.get("loop_count", 0),
                "word_count": len(report.split()) if report else 0,
                "report": report
            }
        })

        # Update collector with final state
        collector.log_interaction(session_id, query, final_state, report)

    except WebSocketDisconnect:
        print(f"WebSocket disconnected: {session_id}")
    except Exception as e:
        try:
            await websocket.send_json({
                "type": "error",
                "data": {"message": f"Agent error: {str(e)}"}
            })
        except Exception:
            pass
        print(f"WebSocket error for {session_id}: {e}")
    finally:
        active_connections.pop(session_id, None)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
