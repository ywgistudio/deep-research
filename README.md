# Deep Research

Multi-agent deep research using Claude Agent SDK. Spawns parallel sub-agents for comprehensive research with web search, data analysis, chart generation, and report synthesis.

## Features

- **Parallel Researchers**: Multiple sub-agents search the web simultaneously for different aspects of a topic
- **Data Analyst**: Extracts quantitative data and generates matplotlib charts
- **Report Writer**: Synthesizes findings into a comprehensive report
- **Progress Tracking**: Real-time visibility into sub-agent activity
- **Cost Efficient**: Uses Haiku for sub-agents by default

## Installation

```bash
# Clone the repo
git clone https://github.com/ywgistudio/deep-research.git
cd deep-research

# Install with uv (recommended)
uv sync

# Or with pip
pip install -e .
```

## Requirements

- Python 3.11+
- Claude CLI 2.1.32+ (install with `npm install -g @anthropic-ai/claude-code`)
- `ANTHROPIC_API_KEY` environment variable

## Usage

### CLI

```bash
# Basic usage
deep-research "State of nuclear fusion energy 2025"

# With options
deep-research "Bitcoin ETF market analysis" \
  --output ./btc_research \
  --model sonnet \
  --subagent-model haiku
```

### Python API

```python
import asyncio
from deep_research import research

result = asyncio.run(research(
    topic="Quantum computing breakthroughs 2025",
    output_dir="./quantum_research",
    model="sonnet",
    subagent_model="haiku"
))

print(f"Report: {result['report_path']}")
print(f"Cost: ${result['total_cost_usd']:.4f}")
```

## Output Structure

```
research_output/
├── files/
│   ├── research_notes/    # Markdown findings from researchers
│   ├── charts/            # PNG visualizations
│   ├── data/              # Extracted data summaries
│   └── reports/           # PDF reports (if generated)
└── research_report.md     # Main text report
```

## How It Works

1. **Lead Agent** (sonnet) decomposes the topic into 3-5 research angles
2. **Researcher Sub-agents** (haiku) search the web in parallel, each covering one angle
3. **Data Analyst** (haiku) reads all research notes, extracts numbers, generates charts
4. **Report Writer** (haiku) synthesizes everything into a final report

Typical run: 2-4 minutes, 50+ web searches, 4-6 charts.

## Configuration

### Environment Variables

- `ANTHROPIC_API_KEY` - Required. Your Anthropic API key.

### CLI Options

| Option | Default | Description |
|--------|---------|-------------|
| `-o, --output` | `./research_output` | Output directory |
| `-m, --model` | `sonnet` | Lead agent model |
| `--subagent-model` | `haiku` | Sub-agent model |
| `-q, --quiet` | false | Suppress progress output |

## Cost Estimates

Using default settings (sonnet lead + haiku sub-agents):
- Simple topic: ~$0.10-0.20
- Complex topic: ~$0.30-0.50

## Troubleshooting

### "Hook signature error"
Update Claude CLI: `claude update` (requires 2.1.32+)

### "ANTHROPIC_API_KEY not set"
Export your API key: `export ANTHROPIC_API_KEY=sk-ant-...`

### Timeout issues
The default timeout may be too short for complex topics. The research continues until completion or manual interruption.

## License

MIT

## Credits

Built on [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk) by Anthropic.
