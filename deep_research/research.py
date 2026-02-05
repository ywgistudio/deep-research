#!/usr/bin/env python3
"""
Deep Research - Multi-agent research using Claude Agent SDK.

Spawns parallel sub-agents for comprehensive research with:
- Multiple parallel researchers for web search
- Data analyst for charts and quantitative analysis  
- Report writer for final synthesis
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional, Literal
from collections import defaultdict
from dataclasses import dataclass, field, asdict

from dotenv import load_dotenv

# Load .env from current directory or package directory
load_dotenv()
load_dotenv(Path(__file__).parent.parent / ".env")

from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions, AgentDefinition, HookMatcher
from claude_agent_sdk.types import HookInput, HookContext, HookJSONOutput


@dataclass
class Source:
    """A research source/citation."""
    url: str
    title: str = ""
    query: str = ""
    agent: str = ""
    timestamp: str = ""


@dataclass 
class AgentStats:
    """Statistics for a single agent."""
    agent_id: str
    agent_type: str
    tool_calls: int = 0
    web_searches: int = 0
    files_written: int = 0
    spawned_at: str = ""
    description: str = ""


@dataclass
class ResearchResult:
    """Complete research result with metadata."""
    topic: str
    output_dir: str
    report: str
    report_path: str
    
    # Timing
    started_at: str = ""
    completed_at: str = ""
    duration_seconds: float = 0.0
    
    # Stats
    total_tool_calls: int = 0
    total_web_searches: int = 0
    subagents_spawned: int = 0
    
    # Sources
    sources: list = field(default_factory=list)
    
    # Agent breakdown
    agents: list = field(default_factory=list)
    
    # Cost
    total_cost_usd: float = 0.0
    
    # SDK result
    sdk_duration_ms: int = 0
    sdk_num_turns: int = 0
    is_error: bool = False
    
    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return asdict(self)
    
    def to_json(self, indent: int = 2) -> str:
        """Convert to JSON string."""
        return json.dumps(self.to_dict(), indent=indent, default=str)


class ResearchTracker:
    """Tracks sub-agent activity, sources, and costs during research."""
    
    def __init__(self, verbose: bool = True, log_file: Optional[Path] = None):
        self.verbose = verbose
        self.log_file = log_file
        
        # Agent tracking
        self.subagent_counters: dict[str, int] = defaultdict(int)
        self._current_parent_id: Optional[str] = None
        self.sessions: dict[str, AgentStats] = {}
        
        # Source tracking
        self.sources: list[Source] = []
        self._pending_queries: dict[str, str] = {}  # tool_use_id -> query
        
        # Stats
        self.total_tool_calls = 0
        self.total_web_searches = 0
        
        # Event log
        if log_file:
            self._log_handle = open(log_file, 'w')
        else:
            self._log_handle = None
    
    def _log_event(self, event: dict):
        """Write event to JSONL log."""
        if self._log_handle:
            self._log_handle.write(json.dumps(event) + "\n")
            self._log_handle.flush()
    
    def _print(self, msg: str, end: str = "\n"):
        """Print if verbose mode."""
        if self.verbose:
            print(msg, file=sys.stderr, end=end, flush=True)
    
    def register_subagent(self, tool_use_id: str, subagent_type: str, description: str) -> str:
        """Register a new sub-agent spawn."""
        self.subagent_counters[subagent_type] += 1
        agent_id = f"{subagent_type.upper()}-{self.subagent_counters[subagent_type]}"
        
        stats = AgentStats(
            agent_id=agent_id,
            agent_type=subagent_type,
            spawned_at=datetime.now().isoformat(),
            description=description[:200]
        )
        self.sessions[tool_use_id] = stats
        
        self._log_event({
            "event": "agent_spawn",
            "timestamp": stats.spawned_at,
            "agent_id": agent_id,
            "agent_type": subagent_type,
            "description": description[:200]
        })
        
        return agent_id
    
    def set_context(self, parent_id: Optional[str]):
        """Set current execution context."""
        self._current_parent_id = parent_id
    
    def get_current_agent(self) -> Optional[AgentStats]:
        """Get current agent stats."""
        if self._current_parent_id and self._current_parent_id in self.sessions:
            return self.sessions[self._current_parent_id]
        return None
    
    def get_agent_label(self) -> str:
        """Get label for current agent."""
        agent = self.get_current_agent()
        return agent.agent_id if agent else "MAIN"
    
    async def pre_tool_use_hook(
        self, 
        hook_input: HookInput, 
        tool_use_id: Optional[str], 
        context: HookContext
    ) -> HookJSONOutput:
        """Hook for pre-tool-use events."""
        tool_name = hook_input.get('tool_name', 'unknown')
        tool_input = hook_input.get('tool_input', {})
        timestamp = datetime.now().isoformat()
        label = self.get_agent_label()
        
        # Track stats
        self.total_tool_calls += 1
        agent = self.get_current_agent()
        if agent:
            agent.tool_calls += 1
        
        # Track web searches and capture queries
        if tool_name == 'WebSearch':
            self.total_web_searches += 1
            if agent:
                agent.web_searches += 1
            query = tool_input.get('query', '')
            if tool_use_id and query:
                self._pending_queries[tool_use_id] = query
        
        # Track file writes
        if tool_name == 'Write' and agent:
            agent.files_written += 1
        
        # Log event
        self._log_event({
            "event": "tool_start",
            "timestamp": timestamp,
            "agent": label,
            "tool": tool_name,
            "tool_use_id": tool_use_id,
            "input_preview": str(tool_input)[:200] if tool_input else None
        })
        
        # Print progress
        self._print(f"[{label}] → {tool_name}")
        
        return {'continue_': True}
    
    async def post_tool_use_hook(
        self, 
        hook_input: HookInput, 
        tool_use_id: Optional[str], 
        context: HookContext
    ) -> HookJSONOutput:
        """Hook for post-tool-use events."""
        tool_name = hook_input.get('tool_name', 'unknown')
        tool_response = hook_input.get('tool_response', {})
        timestamp = datetime.now().isoformat()
        label = self.get_agent_label()
        
        # Extract sources from web search results
        if tool_name == 'WebSearch' and tool_use_id:
            query = self._pending_queries.pop(tool_use_id, '')
            results = []
            
            # Handle different response formats
            if isinstance(tool_response, dict):
                results = tool_response.get('results', [])
            elif isinstance(tool_response, list):
                results = tool_response
            
            for result in results[:5]:  # Top 5 results per search
                if isinstance(result, dict):
                    url = result.get('url', '')
                    title = result.get('title', '')
                    if url:
                        # Clean up title (remove external content markers)
                        title = title.replace('<<<EXTERNAL_UNTRUSTED_CONTENT>>>', '')
                        title = title.replace('<<<END_EXTERNAL_UNTRUSTED_CONTENT>>>', '')
                        title = title.replace('Source: Web Search', '').strip()
                        title = title.replace('\n', ' ').strip()
                        if title.startswith('---'):
                            title = title[3:].strip()
                        
                        self.sources.append(Source(
                            url=url,
                            title=title,
                            query=query,
                            agent=label,
                            timestamp=timestamp
                        ))
        
        # Log event
        self._log_event({
            "event": "tool_end",
            "timestamp": timestamp,
            "agent": label,
            "tool": tool_name,
            "tool_use_id": tool_use_id
        })
        
        return {'continue_': True}
    
    def get_unique_sources(self) -> list[Source]:
        """Get deduplicated sources."""
        seen = set()
        unique = []
        for source in self.sources:
            if source.url not in seen:
                seen.add(source.url)
                unique.append(source)
        return unique
    
    def close(self):
        """Close log file."""
        if self._log_handle:
            self._log_handle.close()


def load_prompt(filename: str) -> str:
    """Load a prompt from the prompts directory."""
    prompt_path = Path(__file__).parent / "prompts" / filename
    with open(prompt_path, "r", encoding="utf-8") as f:
        return f.read().strip()


def extract_sources_from_files(output_dir: Path) -> list[Source]:
    """Extract URLs from research notes and other output files."""
    import re
    
    sources = []
    url_pattern = re.compile(r'https?://[^\s<>"\')\]]+')
    seen_urls = set()
    
    # Check research notes
    notes_dir = output_dir / "files" / "research_notes"
    if notes_dir.exists():
        for note_file in notes_dir.glob("*.md"):
            content = note_file.read_text()
            urls = url_pattern.findall(content)
            for url in urls:
                # Clean up URL (remove trailing punctuation)
                url = url.rstrip('.,;:')
                if url not in seen_urls:
                    seen_urls.add(url)
                    sources.append(Source(
                        url=url,
                        title="",
                        query="",
                        agent=note_file.stem,
                        timestamp=datetime.now().isoformat()
                    ))
    
    # Check main report
    report_file = output_dir / "research_report.md"
    if report_file.exists():
        content = report_file.read_text()
        urls = url_pattern.findall(content)
        for url in urls:
            url = url.rstrip('.,;:')
            if url not in seen_urls:
                seen_urls.add(url)
                sources.append(Source(
                    url=url,
                    title="",
                    query="",
                    agent="report",
                    timestamp=datetime.now().isoformat()
                ))
    
    return sources


def get_enhanced_lead_prompt(mode: str, num_researchers: int) -> str:
    """Get lead agent prompt enhanced for research mode."""
    base_prompt = load_prompt("lead_agent.txt")
    
    mode_instructions = {
        "quick": f"""
RESEARCH MODE: QUICK
- Spawn exactly {num_researchers} researchers, no more
- Each researcher should do 3-5 web searches maximum
- Focus on getting key facts quickly
- Skip data analyst and report writer - synthesize findings yourself
- Prioritize speed over comprehensiveness
""",
        "standard": f"""
RESEARCH MODE: STANDARD  
- Spawn {num_researchers} researchers for parallel research
- Each researcher should do 8-12 web searches
- After researchers complete, spawn data-analyst for charts
- Synthesize findings into a comprehensive report
""",
        "thorough": f"""
RESEARCH MODE: THOROUGH
- Spawn {num_researchers} researchers covering all angles
- Each researcher should do 15-20 web searches, exploring deeply
- Cross-reference findings between researchers
- After researchers complete, spawn data-analyst for detailed charts
- Then spawn report-writer for a formal, well-structured report
- Include executive summary, detailed findings, and recommendations
- Cite all sources properly
""",
        "comprehensive": f"""
RESEARCH MODE: COMPREHENSIVE (Browser-quality research)

STEP 1: DECOMPOSITION
Break this topic into {num_researchers} DISTINCT research areas that can be researched independently.
Think breadth-first - what are ALL the angles someone would want to know about this topic?

Example decomposition for "Bitcoin ETFs":
1. Fund Comparison & Market Data - expense ratios, AUM, volumes, custodians
2. Market Impact, Flows & Performance - inflows/outflows, price correlation, tracking error
3. Regulatory & Structural Developments - new approvals, SEC stance, in-kind redemption
4. Investment Strategy & Tax - tax implications, portfolio allocation, retirement accounts
5. Global Context & Latest News - international offerings, recent developments
6. Institutional Adoption - which institutions are buying, 13F filings
7. Competitive Landscape - comparison between providers, fee wars

STEP 2: PARALLEL RESEARCH
- Spawn {num_researchers} researchers in PARALLEL, one per research area
- Each researcher should gather 80-100+ sources through iterative searching
- Researchers should search, analyze gaps, then search again for missing info

STEP 3: SYNTHESIS
- After ALL researchers complete, synthesize findings
- Spawn data-analyst for quantitative analysis and charts
- Then spawn report-writer for comprehensive PDF report
- Final report should cite sources and include data visualizations

TARGET: 400-600+ total sources across all research threads
"""
    }
    
    return base_prompt + "\n\n" + mode_instructions.get(mode, mode_instructions["standard"])


def get_enhanced_researcher_prompt(mode: str = "standard") -> str:
    """Get enhanced researcher prompt with better source tracking."""
    base_prompt = load_prompt("researcher.txt")
    
    if mode == "comprehensive":
        enhancement = """

COMPREHENSIVE RESEARCH INSTRUCTIONS:

You are gathering sources for a research report. Your goal is to find 80-100+ unique sources.

ITERATIVE SEARCH STRATEGY:
1. INITIAL BROAD SEARCH (5-8 searches)
   - Start with broad queries about your topic
   - Note what subtopics and angles emerge
   
2. DEEP DIVE SEARCHES (10-15 searches)
   - Search for specific statistics and data
   - Search for recent news (add "2025" or "2026" to queries)
   - Search for expert opinions and analysis
   - Search for primary sources (official reports, filings, announcements)
   
3. GAP ANALYSIS (5-10 searches)
   - What questions haven't been answered yet?
   - What claims need verification from additional sources?
   - What related topics should be explored?
   
4. FINAL COVERAGE (5-10 searches)
   - Fill remaining gaps
   - Get alternative perspectives
   - Find the most authoritative sources

SEARCH QUERY TIPS:
- Use specific terms, not generic ones
- Add dates to get recent information
- Search for "[topic] statistics data"
- Search for "[topic] analysis report"
- Search for "[topic] expert opinion"
- Search company/organization names directly
- Use quotes for exact phrases

SOURCE DOCUMENTATION:
- Record EVERY URL you find useful
- Note the source domain (e.g., finance.yahoo.com, reuters.com)
- Include specific data points with their sources
- End your research note with a complete "## Sources" section listing ALL URLs

MINIMUM TARGET: 80 unique sources with URLs documented
"""
    else:
        enhancement = """

ADDITIONAL INSTRUCTIONS:
- Always note the source URL for every fact you include
- Include specific numbers, dates, and statistics when available
- If sources conflict, note the discrepancy
- Organize findings with clear headers
- End each research note with a "Sources" section listing all URLs used
"""
    return base_prompt + enhancement


async def research(
    topic: str, 
    output_dir: str = "./research_output",
    model: str = "sonnet",
    subagent_model: str = "haiku",
    mode: Literal["quick", "standard", "thorough", "comprehensive"] = "standard",
    num_researchers: int = 4,
    verbose: bool = True,
    json_output: bool = False
) -> ResearchResult:
    """
    Run multi-agent research on a topic.
    
    Args:
        topic: Research topic/question
        output_dir: Directory for output files
        model: Model for lead agent (sonnet/opus/haiku)
        subagent_model: Model for sub-agents (haiku recommended for cost)
        mode: Research depth - quick/standard/thorough/comprehensive
        num_researchers: Number of parallel researchers (2-8)
        verbose: Print progress to stderr
        json_output: If True, prints JSON result to stdout instead of report
    
    Returns:
        ResearchResult with all data and metadata
    """
    
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise ValueError("ANTHROPIC_API_KEY environment variable not set")
    
    # Validate inputs - comprehensive mode allows more researchers
    max_researchers = 8 if mode == "comprehensive" else 6
    num_researchers = max(2, min(max_researchers, num_researchers))
    
    # Set defaults based on mode
    if mode == "comprehensive" and num_researchers < 5:
        num_researchers = 7  # Default to 7 for comprehensive
    
    # Create output directory
    output_path = Path(output_dir).resolve()
    output_path.mkdir(parents=True, exist_ok=True)
    
    # Create event log
    log_file = output_path / "events.jsonl"
    
    # Initialize result
    result = ResearchResult(
        topic=topic,
        output_dir=str(output_path),
        report="",
        report_path=str(output_path / "research_report.md"),
        started_at=datetime.now().isoformat()
    )
    
    # Load prompts (enhanced versions)
    lead_prompt = get_enhanced_lead_prompt(mode, num_researchers)
    researcher_prompt = get_enhanced_researcher_prompt(mode)
    data_analyst_prompt = load_prompt("data_analyst.txt")
    report_writer_prompt = load_prompt("report_writer.txt")
    
    # Initialize tracker
    tracker = ResearchTracker(verbose=verbose, log_file=log_file)
    
    # Define sub-agents
    agents = {
        "researcher": AgentDefinition(
            description=(
                "Web research agent. Searches for information and writes detailed "
                "findings with source citations to files/research_notes/. Use for "
                "gathering facts, statistics, and source material on any topic."
            ),
            tools=["WebSearch", "Write"],
            prompt=researcher_prompt,
            model=subagent_model
        ),
        "data-analyst": AgentDefinition(
            description=(
                "Data analysis agent. Reads research notes from files/research_notes/, "
                "extracts quantitative data, and generates matplotlib charts saved to "
                "files/charts/. Also writes data summaries to files/data/."
            ),
            tools=["Glob", "Read", "Bash", "Write"],
            prompt=data_analyst_prompt,
            model=subagent_model
        ),
        "report-writer": AgentDefinition(
            description=(
                "Report writing agent. Reads research notes, data summaries, and charts "
                "to synthesize a comprehensive PDF report saved to files/reports/. "
                "Creates professional, well-structured documents with citations."
            ),
            tools=["Skill", "Write", "Glob", "Read", "Bash"],
            prompt=report_writer_prompt,
            model=subagent_model
        )
    }
    
    # Configure hooks
    hooks = {
        'PreToolUse': [
            HookMatcher(
                matcher=None,
                hooks=[tracker.pre_tool_use_hook]
            )
        ],
        'PostToolUse': [
            HookMatcher(
                matcher=None,
                hooks=[tracker.post_tool_use_hook]
            )
        ]
    }
    
    options = ClaudeAgentOptions(
        permission_mode="bypassPermissions",
        system_prompt=lead_prompt,
        allowed_tools=["Task"],
        agents=agents,
        hooks=hooks,
        model=model,
        cwd=str(output_path)
    )
    
    if verbose:
        print(f"{'='*60}", file=sys.stderr)
        print(f"Deep Research - {mode.upper()} mode", file=sys.stderr)
        print(f"{'='*60}", file=sys.stderr)
        print(f"Topic: {topic}", file=sys.stderr)
        print(f"Output: {output_path}", file=sys.stderr)
        print(f"Researchers: {num_researchers}", file=sys.stderr)
        print(f"{'='*60}", file=sys.stderr)
    
    full_response = []
    
    try:
        async with ClaudeSDKClient(options=options) as client:
            await client.query(prompt=f"Research the following topic comprehensively: {topic}")
            
            async for msg in client.receive_response():
                msg_type = type(msg).__name__
                
                if msg_type == 'AssistantMessage':
                    for block in msg.content:
                        block_type = type(block).__name__
                        
                        if block_type == 'TextBlock':
                            full_response.append(block.text)
                            if verbose and not json_output:
                                print(block.text, end='', flush=True)
                        
                        elif block_type == 'ToolUseBlock':
                            if block.name == 'Task':
                                # Agent type is in 'agent' field of Task input
                                subagent_type = block.input.get('agent', 'researcher')
                                description = block.input.get('prompt', '')[:200]
                                subagent_id = tracker.register_subagent(
                                    block.id, 
                                    subagent_type, 
                                    description
                                )
                                if verbose:
                                    print(f"\n[Spawning {subagent_id}]", file=sys.stderr, flush=True)
                    
                    if hasattr(msg, 'parent_tool_use_id'):
                        tracker.set_context(msg.parent_tool_use_id)
                
                elif msg_type == 'ResultMessage':
                    result.sdk_duration_ms = msg.duration_ms
                    result.sdk_num_turns = msg.num_turns
                    result.total_cost_usd = msg.total_cost_usd or 0.0
                    result.is_error = msg.is_error
                    
                    if verbose:
                        print(f"\n\n{'='*60}", file=sys.stderr)
                        print("Research complete.", file=sys.stderr)
                        if msg.total_cost_usd:
                            print(f"Cost: ${msg.total_cost_usd:.4f}", file=sys.stderr)
        
        # Compile results
        result.completed_at = datetime.now().isoformat()
        result.duration_seconds = (
            datetime.fromisoformat(result.completed_at) - 
            datetime.fromisoformat(result.started_at)
        ).total_seconds()
        
        result.report = '\n'.join(full_response)
        result.total_tool_calls = tracker.total_tool_calls
        result.total_web_searches = tracker.total_web_searches
        result.subagents_spawned = sum(tracker.subagent_counters.values())
        
        # Collect sources from tracker and files
        tracker_sources = tracker.get_unique_sources()
        file_sources = extract_sources_from_files(output_path)
        
        # Merge and deduplicate
        all_sources = tracker_sources + file_sources
        seen_urls = set()
        unique_sources = []
        for s in all_sources:
            if s.url not in seen_urls:
                seen_urls.add(s.url)
                unique_sources.append(s)
        
        result.sources = [asdict(s) for s in unique_sources]
        
        # Collect agent stats
        result.agents = [asdict(s) for s in tracker.sessions.values()]
        
        # Write report to file
        report_path = Path(result.report_path)
        report_path.write_text(result.report)
        
        # Write sources to file
        sources_path = output_path / "sources.json"
        sources_path.write_text(json.dumps(result.sources, indent=2))
        
        # Write full result metadata
        metadata_path = output_path / "metadata.json"
        metadata_path.write_text(result.to_json())
        
        if verbose:
            print(f"{'='*60}", file=sys.stderr)
            print(f"Duration: {result.duration_seconds:.1f}s", file=sys.stderr)
            print(f"Tool calls: {result.total_tool_calls}", file=sys.stderr)
            print(f"Web searches: {result.total_web_searches}", file=sys.stderr)
            print(f"Sub-agents: {result.subagents_spawned}", file=sys.stderr)
            print(f"Sources: {len(result.sources)}", file=sys.stderr)
            print(f"Output: {output_path}", file=sys.stderr)
            print(f"{'='*60}", file=sys.stderr)
        
        return result
        
    except Exception as e:
        result.is_error = True
        result.completed_at = datetime.now().isoformat()
        if verbose:
            print(f"Error: {e}", file=sys.stderr)
        raise
    finally:
        tracker.close()


def main():
    """CLI entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Deep Research - Multi-agent research using Claude Agent SDK",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  deep-research "State of nuclear fusion 2025"
  deep-research "Bitcoin ETF analysis" -m thorough -o ./btc_research
  deep-research "Quick summary of AI news" -m quick --json
  deep-research "Bitcoin ETFs" -m comprehensive -n 7   # Browser-quality research
  
Modes:
  quick         - Fast research, 3-5 searches per researcher, no charts
  standard      - Balanced depth, 8-12 searches, includes charts  
  thorough      - Deep research, 15-20 searches, full report with citations
  comprehensive - Browser-quality, 7 researchers, 80-100 sources each, 500+ total
"""
    )
    parser.add_argument("topic", help="Research topic or question")
    parser.add_argument(
        "-o", "--output", 
        default="./research_output",
        help="Output directory (default: ./research_output)"
    )
    parser.add_argument(
        "-m", "--mode",
        default="standard",
        choices=["quick", "standard", "thorough", "comprehensive"],
        help="Research mode (default: standard)"
    )
    parser.add_argument(
        "--model",
        default="sonnet",
        choices=["sonnet", "opus", "haiku"],
        help="Lead agent model (default: sonnet)"
    )
    parser.add_argument(
        "--subagent-model",
        default="haiku",
        choices=["sonnet", "opus", "haiku"],
        help="Sub-agent model (default: haiku)"
    )
    parser.add_argument(
        "-n", "--num-researchers",
        type=int,
        default=4,
        help="Number of parallel researchers, 2-8 (default: 4, comprehensive defaults to 7)"
    )
    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="Suppress progress output"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON instead of report"
    )
    
    args = parser.parse_args()
    
    result = asyncio.run(research(
        topic=args.topic,
        output_dir=args.output,
        model=args.model,
        subagent_model=args.subagent_model,
        mode=args.mode,
        num_researchers=args.num_researchers,
        verbose=not args.quiet,
        json_output=args.json
    ))
    
    # Output
    if args.json:
        print(result.to_json())
    else:
        print("\n" + "=" * 60)
        print("RESEARCH REPORT")
        print("=" * 60 + "\n")
        print(result.report)
        
        if result.sources:
            print("\n" + "=" * 60)
            print(f"SOURCES ({len(result.sources)} unique)")
            print("=" * 60)
            for i, source in enumerate(result.sources[:20], 1):
                title = source.get('title', 'Untitled')[:60]
                url = source.get('url', '')
                print(f"{i}. {title}")
                print(f"   {url}")


if __name__ == "__main__":
    main()
