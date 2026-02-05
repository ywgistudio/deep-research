# Deep Research

Multi-agent deep research using Claude Agent SDK. Spawns parallel sub-agents for comprehensive research with web search, data analysis, chart generation, and report synthesis.

## Features

- **Parallel Researchers**: Multiple sub-agents search the web simultaneously
- **Research Modes**: Quick (fast), Standard (balanced), Thorough (comprehensive)
- **Source Tracking**: Automatically collects and deduplicates all URLs cited
- **Data Analyst**: Extracts quantitative data and generates matplotlib charts
- **Report Synthesis**: Combines findings into structured reports
- **JSON Output**: Machine-readable results for automation
- **Event Logging**: JSONL event stream for debugging/analysis
- **Cost Tracking**: Detailed API cost breakdown

## Installation

```bash
git clone https://github.com/ywgistudio/deep-research.git
cd deep-research
uv sync
cp .env.example .env  # add your ANTHROPIC_API_KEY
```

## Requirements

- Python 3.11+
- Claude CLI 2.1.32+ (`npm install -g @anthropic-ai/claude-code`)
- `ANTHROPIC_API_KEY` environment variable

## Usage

### CLI

```bash
# Standard research
deep-research "State of nuclear fusion energy 2025"

# Quick research (faster, less depth)
deep-research "Latest AI news" -m quick

# Thorough research (comprehensive, more sources)
deep-research "Bitcoin ETF market analysis" -m thorough -o ./btc_research

# JSON output for automation
deep-research "Quantum computing progress" --json > result.json

# Custom settings
deep-research "Topic" \
  --mode thorough \
  --num-researchers 5 \
  --model sonnet \
  --subagent-model haiku \
  --output ./my_research
```

### Python API

```python
import asyncio
from deep_research import research

result = asyncio.run(research(
    topic="Quantum computing breakthroughs 2025",
    output_dir="./quantum_research",
    mode="thorough",        # quick | standard | thorough
    num_researchers=4,      # 2-6 parallel researchers
    model="sonnet",         # lead agent model
    subagent_model="haiku", # sub-agent model (cost-effective)
    json_output=False       # set True to suppress report printing
))

# Access results
print(f"Duration: {result.duration_seconds}s")
print(f"Cost: ${result.total_cost_usd:.4f}")
print(f"Sources: {len(result.sources)}")
print(f"Report: {result.report_path}")

# Get as JSON
print(result.to_json())
```

## Research Modes

| Mode | Researchers | Searches/Agent | Target Sources | Use Case |
|------|-------------|----------------|----------------|----------|
| `quick` | 2-4 | 3-5 | 20-40 | Fast facts, summaries |
| `standard` | 4 | 8-12 | 50-100 | General research |
| `thorough` | 4-6 | 15-20 | 100-200 | Deep dives, reports |
| `comprehensive` | 5-8 | 25-40 (iterative) | 400-600+ | Browser-quality research |

### Comprehensive Mode

Matches Claude's browser research quality:
- Decomposes topic into 5-7 distinct research areas
- Each researcher does iterative searching (broad → deep → gaps → coverage)
- Targets 80-100 sources per research thread
- Total: 400-600+ sources across all threads

```bash
deep-research "Bitcoin ETFs as of early 2026" -m comprehensive -n 7
```

## Output Structure

```
research_output/
├── files/
│   ├── research_notes/    # Markdown findings from each researcher
│   ├── charts/            # PNG visualizations (if generated)
│   ├── data/              # Extracted data summaries
│   └── reports/           # PDF reports (thorough mode)
├── research_report.md     # Main synthesized report
├── sources.json           # All unique sources with metadata
├── metadata.json          # Full result object (timing, costs, stats)
└── events.jsonl           # Event log for debugging
```

## Result Object

The `ResearchResult` object contains:

```python
{
    "topic": "Research topic",
    "output_dir": "/path/to/output",
    "report": "Full report text...",
    "report_path": "/path/to/research_report.md",
    
    # Timing
    "started_at": "2025-02-05T14:30:00",
    "completed_at": "2025-02-05T14:33:00",
    "duration_seconds": 180.5,
    
    # Stats
    "total_tool_calls": 67,
    "total_web_searches": 45,
    "subagents_spawned": 5,
    
    # Sources (deduplicated)
    "sources": [
        {"url": "https://...", "title": "...", "query": "...", "agent": "RESEARCHER-1"}
    ],
    
    # Per-agent breakdown
    "agents": [
        {"agent_id": "RESEARCHER-1", "tool_calls": 12, "web_searches": 10, ...}
    ],
    
    # Cost
    "total_cost_usd": 0.35,
    
    # SDK info
    "sdk_duration_ms": 175000,
    "sdk_num_turns": 23,
    "is_error": false
}
```

## Cost Estimates

Using default settings (sonnet lead + haiku sub-agents):

| Mode | Typical Duration | Typical Cost |
|------|------------------|--------------|
| quick | 1-2 min | $0.05-0.15 |
| standard | 2-4 min | $0.15-0.35 |
| thorough | 4-8 min | $0.35-0.75 |

## Integration Examples

### Cron Job

```bash
# Run nightly research, save with date
0 2 * * * cd /path/to/deep-research && \
  ./venv/bin/deep-research "AI industry news today" \
  -m quick \
  -o "/data/research/$(date +\%Y-\%m-\%d)" \
  --json > "/data/research/$(date +\%Y-\%m-\%d)/result.json"
```

### OpenClaw Integration

```python
# Via exec tool
exec("deep-research 'topic' --json -o /tmp/research", timeout=300)

# Or via sessions_spawn for background execution
sessions_spawn(
    task="Run deep-research on 'topic' and summarize findings",
    runTimeoutSeconds=600
)
```

### Webhook/API

```python
from fastapi import FastAPI
from deep_research import research

app = FastAPI()

@app.post("/research")
async def run_research(topic: str, mode: str = "standard"):
    result = await research(topic=topic, mode=mode)
    return result.to_dict()
```

## Troubleshooting

### "Hook signature error"
Update Claude CLI: `claude update` (requires 2.1.32+)

### "ANTHROPIC_API_KEY not set"
```bash
export ANTHROPIC_API_KEY=sk-ant-...
# or add to .env file
```

### Timeout/killed process
Long research can take 5+ minutes. Increase timeouts or use `--mode quick`.

### No charts generated
Charts require matplotlib in the Claude CLI environment. The data analyst may skip charts if no quantitative data is found.

## License

MIT

## Credits

Built on [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk) by Anthropic.
