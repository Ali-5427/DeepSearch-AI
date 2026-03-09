# Deep Search Agent

A full-stack AI research agent with LangGraph orchestration, real-time WebSocket streaming, and adaptive learning.

## Stack
- **Frontend**: Vanilla HTML + CSS + JavaScript (dark cyberpunk theme)
- **Backend**: Python + FastAPI + WebSockets
- **AI Orchestration**: LangGraph state machine (7 nodes)
- **Local AI**: Ollama (Qwen 2.5 Coder 14B)
- **Search**: DuckDuckGo Search (free, no API key)
- **Scraping**: Crawl4AI (free, no API key)
- **Memory**: ChromaDB + SQLite
- **Report Writing**: Anthropic Claude API

## Setup

### 1. Prerequisites
- Python 3.10+
- [Ollama](https://ollama.ai) installed and running
- Anthropic API key

### 2. Install Ollama model
```bash
ollama pull qwen2.5-coder:14b
```

### 3. Install Python dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure environment
```bash
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY
```

### 5. Run the backend
```bash
cd deep-search-agent
python -m uvicorn backend.main:app --reload --port 8000
```

### 6. Open the UI
Visit: http://localhost:8000

## Architecture

```
Query Input
    ↓
[Planner] → generates 4-6 sub-tasks (Ollama)
    ↓
[Searcher] → DuckDuckGo search per sub-task
    ↓
[Scraper] → Crawl4AI scrapes each URL
    ↓
[Verifier] → scores sources 0-100 (Ollama)
    ↓
[Traffic Cop] → routes based on confidence
    ↓ (if confidence < 0.85, loop back)
[Reporter] → generates report (Claude API)
```

## Adaptive Learning

The system logs all interactions to SQLite and can fine-tune the Ollama model:

```bash
# Export training data
python -m adaptive_learning.dataset_builder

# Start auto-trainer (runs every 6 hours)
python -m adaptive_learning.auto_trainer
```

## File Structure

```
deep-search-agent/
├── frontend/          # Vanilla JS SPA
├── backend/           # FastAPI + LangGraph
│   └── nodes/         # 7 agent nodes
├── adaptive_learning/ # Training pipeline
├── memory/            # SQLite + ChromaDB + blacklist
├── models/            # Fine-tuned model storage
└── data/              # Training data JSONL
```
