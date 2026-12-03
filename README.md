# Wingman Core (`accessory`)

Real-time **Active Conversational Co-Pilot** powered by **Speculative Retrieval**.

Unlike passive meeting recorders that summarize conversations *after* they end, Wingman listens word-by-word, detects time and topic triggers mid-sentence, pre-fetches relevant context into RAM before the speaker finishes, and whispers concise 2–5 word micro-nudges into your ear.

## Project Structure

- `memory.py` — Local SQLite + FTS5 memory vault with temporal and keyword filtering.
- `speculative_engine.py` — Streaming token-by-token trigger extractor and speculative pre-fetcher.
- `copilot.py` — Micro-nudge generator and low-latency audio whisper dispatcher.
- `test_simulation.py` — End-to-end conversational stream simulator and latency benchmark.

## Quick Start

```bash
python3 test_simulation.py
```
