#!/usr/bin/env python3
"""
Deep Research - Multi-agent research using Claude Agent SDK.

Spawns parallel sub-agents for comprehensive research with:
- Multiple parallel researchers for web search
- Data analyst for charts and quantitative analysis  
- Report writer for final synthesis
"""

import asyncio
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional
from collections import defaultdict

from dotenv import load_dotenv

# Load .env from current directory or package directory
load_dotenv()
load_dotenv(Path(__file__).parent.parent / ".env")

from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions, AgentDefinition, HookMatcher
from claude_agent_sdk.types import HookInput, HookContext, HookJSONOutput


class ResearchTracker:
    """Tracks sub-agent activity during research."""
    
    def __init__(self, verbose: bool = True):
        self.verbose = verbose
        self.subagent_counters: dict[str, int] = defaultdict(int)
        self._current_parent_id: Optional[str] = None
        self.sessions: dict[str, dict] = {}
        self.tool_calls: list[dict] = []
    
    def register_subagent(self, tool_use_id: str, subagent_type: str, description: str) -> str:
        """Register a new sub-agent spawn."""
        self.subagent_counters[subagent_type] += 1
        subagent_id = f"{subagent_type.upper()}-{self.subagent_counters[subagent_type]}"
        self.sessions[tool_use_id] = {
            "subagent_id": subagent_id,
            "subagent_type": subagent_type,
            "description": description,
            "spawned_at": datetime.now().isoformat()
        }
        return subagent_id
    
    def set_context(self, parent_id: Optional[str]):
        """Set current execution context."""
        self._current_parent_id = parent_id
    
    def get_agent_label(self) -> str:
        """Get label for current agent."""
        if self._current_parent_id and self._current_parent_id in self.sessions:
            return self.sessions[self._current_parent_id]["subagent_id"]
        return "MAIN"
    
    async def pre_tool_use_hook(
        self, 
        hook_input: HookInput, 
        tool_use_id: Optional[str], 
        context: HookContext
    ) -> HookJSONOutput:
        """Hook for pre-tool-use events."""
        tool_name = hook_input.get('tool_name', 'unknown')
        tool_input = hook_input.get('tool_input', {})
        label = self.get_agent_label()
        
        # Track the call
        self.tool_calls.append({
            "timestamp": datetime.now().isoformat(),
            "agent": label,
            "tool": tool_name,
            "tool_use_id": tool_use_id
        })
        
        # Log to stderr
        if self.verbose:
            print(f"[{label}] → {tool_name}", file=sys.stderr, flush=True)
        
        return {'continue_': True}
    
    async def post_tool_use_hook(
        self, 
        hook_input: HookInput, 
        tool_use_id: Optional[str], 
        context: HookContext
    ) -> HookJSONOutput:
        """Hook for post-tool-use events."""
        return {'continue_': True}


def load_prompt(filename: str) -> str:
    """Load a prompt from the prompts directory."""
    prompt_path = Path(__file__).parent / "prompts" / filename
    with open(prompt_path, "r", encoding="utf-8") as f:
        return f.read().strip()


async def research(
    topic: str, 
    output_dir: str = "./research_output",
    model: str = "sonnet",
    subagent_model: str = "haiku",
    verbose: bool = True
) -> dict:
    """
    Run multi-agent research on a topic.
    
    Args:
        topic: Research topic/question
        output_dir: Directory for output files
        model: Model for lead agent (sonnet/opus/haiku)
        subagent_model: Model for sub-agents (haiku recommended for cost)
        verbose: Print progress to stderr
    
    Returns:
        dict with research results and metadata
    """
    
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise ValueError("ANTHROPIC_API_KEY environment variable not set")
    
    # Create output directory
    output_path = Path(output_dir).resolve()
    output_path.mkdir(parents=True, exist_ok=True)
    
    # Load prompts
    lead_prompt = load_prompt("lead_agent.txt")
    researcher_prompt = load_prompt("researcher.txt")
    data_analyst_prompt = load_prompt("data_analyst.txt")
    report_writer_prompt = load_prompt("report_writer.txt")
    
    # Initialize tracker
    tracker = ResearchTracker(verbose=verbose)
    
    # Define sub-agents
    agents = {
        "researcher": AgentDefinition(
            description=(
                "Web research agent. Searches for information and writes detailed "
                "findings to files/research_notes/. Use for gathering facts, statistics, "
                "and source material on any topic."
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
        print(f"Starting research on: {topic}", file=sys.stderr)
        print(f"Output directory: {output_path}", file=sys.stderr)
    
    start_time = datetime.now()
    full_response = []
    result_info = {}
    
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
                            if verbose:
                                print(block.text, end='', flush=True)
                        
                        elif block_type == 'ToolUseBlock':
                            if block.name == 'Task':
                                subagent_type = block.input.get('agent', 'unknown')
                                description = block.input.get('prompt', '')[:100]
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
                    result_info = {
                        "duration_ms": msg.duration_ms,
                        "num_turns": msg.num_turns,
                        "total_cost_usd": msg.total_cost_usd,
                        "is_error": msg.is_error
                    }
                    if verbose:
                        print(f"\n\nResearch complete.", file=sys.stderr)
                        if msg.total_cost_usd:
                            print(f"Cost: ${msg.total_cost_usd:.4f}", file=sys.stderr)
        
        # Write report to file
        report_path = output_path / "research_report.md"
        report_content = '\n'.join(full_response)
        report_path.write_text(report_content)
        
        end_time = datetime.now()
        
        return {
            "topic": topic,
            "output_dir": str(output_path),
            "report_path": str(report_path),
            "report": report_content,
            "duration_seconds": (end_time - start_time).total_seconds(),
            "tool_calls": len(tracker.tool_calls),
            "subagents_spawned": sum(tracker.subagent_counters.values()),
            **result_info
        }
        
    except Exception as e:
        if verbose:
            print(f"Error: {e}", file=sys.stderr)
        raise


def main():
    """CLI entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Deep Research - Multi-agent research using Claude Agent SDK"
    )
    parser.add_argument("topic", help="Research topic or question")
    parser.add_argument(
        "-o", "--output", 
        default="./research_output",
        help="Output directory (default: ./research_output)"
    )
    parser.add_argument(
        "-m", "--model",
        default="sonnet",
        choices=["sonnet", "opus", "haiku"],
        help="Model for lead agent (default: sonnet)"
    )
    parser.add_argument(
        "--subagent-model",
        default="haiku",
        choices=["sonnet", "opus", "haiku"],
        help="Model for sub-agents (default: haiku)"
    )
    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="Suppress progress output"
    )
    
    args = parser.parse_args()
    
    result = asyncio.run(research(
        topic=args.topic,
        output_dir=args.output,
        model=args.model,
        subagent_model=args.subagent_model,
        verbose=not args.quiet
    ))
    
    # Print final report to stdout
    print("\n" + "=" * 60)
    print("RESEARCH REPORT")
    print("=" * 60 + "\n")
    print(result["report"])
    
    # Print summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Duration: {result['duration_seconds']:.1f}s")
    print(f"Tool calls: {result['tool_calls']}")
    print(f"Sub-agents: {result['subagents_spawned']}")
    if result.get('total_cost_usd'):
        print(f"Cost: ${result['total_cost_usd']:.4f}")
    print(f"Output: {result['output_dir']}")


if __name__ == "__main__":
    main()
