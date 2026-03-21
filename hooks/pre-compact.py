#!/usr/bin/env python3
"""
PreCompact Hook — Save working state before context compaction

v2: Upgraded with tool-pair integrity and pre-compression knowledge flush:
  1. Tool-pair integrity — detect tool_call/tool_result pairs and preserve
     them as coherent units in the snapshot (broken pairs = garbage context)
  2. Pre-compression memory flush — extract key decisions, lessons, and findings
     from the full transcript BEFORE compression loses them. Uses heuristic
     extraction (fast, no LLM call needed).
  3. Original working-state capture (files, goals, recent context)

Fires right before Claude Code compresses context.

Setup:
    Add to ~/.claude/settings.json under hooks.PreCompact:
    {
        "hooks": {
            "PreCompact": [{
                "type": "command",
                "command": "python3 /path/to/hooks/pre-compact.py"
            }]
        }
    }
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import urllib.request

# -- Configuration ------------------------------------------------------------

SMEM_URL = os.environ.get("SMEM_URL", "http://localhost:8765")
STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))
CREW_NAME = os.environ.get("CREW_NAME", "xo")
BERTH = STARSHIP_HOME / "berths" / CREW_NAME
BRIEF_FILE = BERTH / "brief.md"
USAGE_LOG = STARSHIP_HOME / "logs" / "smem_usage.jsonl"

PERSONAL_COLLECTION = f"memory_{CREW_NAME}"


def memory_ingest(content: str, collection: str, metadata: dict) -> bool:
    try:
        payload = json.dumps({
            "content": content,
            "collection": collection,
            "metadata": metadata
        }).encode()
        req = urllib.request.Request(
            f"{SMEM_URL}/ingest",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"[PreCompact] memory ingest failed: {e}", file=sys.stderr)
        return False


def log_smem_usage(action: str, collection: str, **extra):
    USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now().isoformat(),
        "action": action,
        "collection": collection,
        "latency_ms": 0,
        "caller": "hook:pre-compact",
        "session": os.environ.get("CLAUDE_SESSION_ID", "unknown")[:8],
        **extra,
    }
    with open(USAGE_LOG, "a") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def parse_transcript(transcript_path: str) -> dict:
    """Extract current working state from transcript with tool-pair tracking."""
    path = Path(transcript_path)
    if not path.exists():
        return {}

    files_modified = []
    recent_assistant_text = []
    recent_user_topics = []

    # Tool-pair integrity tracking
    tool_calls = {}       # tool_use_id -> {name, input_summary}
    tool_results = {}     # tool_use_id -> {content_summary}
    tool_pairs = []       # completed pairs: [{call, result}]
    orphan_calls = []     # tool_calls without results
    orphan_results = []   # tool_results without calls

    # Decision/lesson extraction
    all_assistant_text = []

    for line in path.read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except Exception:
            continue

        role = entry.get("role") or entry.get("type", "")
        msg = entry.get("message", {})

        # User topics (last few)
        if role == "user" or msg.get("role") == "user":
            content = msg.get("content") or entry.get("content", "")
            if isinstance(content, str) and len(content.strip()) > 10:
                first_line = content.strip().splitlines()[0][:100]
                if not first_line.startswith(("<", "[", "{")):
                    recent_user_topics.append(first_line)
            elif isinstance(content, list):
                for c in content:
                    if isinstance(c, dict) and c.get("type") == "text":
                        text = c.get("text", "").strip()
                        if text and len(text) > 10:
                            first_line = text.splitlines()[0][:100]
                            if not first_line.startswith(("<", "[", "{")):
                                recent_user_topics.append(first_line)
                    # Track tool results in user messages (CC puts them here)
                    elif isinstance(c, dict) and c.get("type") == "tool_result":
                        tool_use_id = c.get("tool_use_id", "")
                        result_content = c.get("content", "")
                        if isinstance(result_content, list):
                            result_content = " ".join(
                                r.get("text", "")[:200] for r in result_content
                                if isinstance(r, dict)
                            )
                        elif isinstance(result_content, str):
                            result_content = result_content[:200]
                        if tool_use_id:
                            tool_results[tool_use_id] = {
                                "content": str(result_content)[:200],
                                "is_error": c.get("is_error", False),
                            }

        # Assistant text + tool calls
        if role == "assistant" or msg.get("role") == "assistant":
            content = msg.get("content") or entry.get("content", "")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            text = block.get("text", "").strip()
                            if text and len(text) > 20:
                                recent_assistant_text.append(text[:300])
                                recent_assistant_text = recent_assistant_text[-5:]
                                all_assistant_text.append(text)
                        elif block.get("type") == "tool_use":
                            tool_id = block.get("id", "")
                            tool_name = block.get("name", "")
                            inp = block.get("input") or {}
                            fp = inp.get("file_path", "")

                            if fp and tool_name in ("Edit", "Write"):
                                files_modified.append(fp)

                            # Track tool call for pair matching
                            if tool_id:
                                input_summary = ""
                                if fp:
                                    input_summary = f"file: {fp}"
                                elif inp.get("command"):
                                    input_summary = f"cmd: {inp['command'][:100]}"
                                elif inp.get("pattern"):
                                    input_summary = f"pattern: {inp['pattern'][:80]}"
                                elif inp.get("query"):
                                    input_summary = f"query: {inp['query'][:80]}"

                                tool_calls[tool_id] = {
                                    "name": tool_name,
                                    "input": input_summary,
                                }

    # Match tool pairs
    all_ids = set(tool_calls.keys()) | set(tool_results.keys())
    for tid in all_ids:
        call = tool_calls.get(tid)
        result = tool_results.get(tid)
        if call and result:
            tool_pairs.append({"call": call, "result": result})
        elif call and not result:
            orphan_calls.append(call)
        elif result and not call:
            orphan_results.append(result)

    # Extract decisions and lessons from full assistant text
    decisions = extract_decisions(all_assistant_text)

    return {
        "files_in_flight": list(dict.fromkeys(files_modified))[-10:],
        "current_goal": recent_user_topics[-1] if recent_user_topics else "",
        "recent_topics": list(dict.fromkeys(recent_user_topics))[-5:],
        "assistant_context": recent_assistant_text[-3:],
        "tool_pairs": len(tool_pairs),
        "orphan_calls": len(orphan_calls),
        "orphan_results": len(orphan_results),
        "tool_summary": summarize_tool_pairs(tool_pairs[-20:]),
        "decisions": decisions,
    }


def extract_decisions(assistant_blocks: list[str]) -> list[str]:
    """Pull out sentences that sound like decisions, fixes, or lessons.

    This is the pre-compression flush -- capturing knowledge that would
    otherwise be lost when context gets compressed.
    """
    keywords = [
        "the issue was", "fixed by", "the problem", "root cause",
        "decided to", "chose", "because", "the fix",
        "lesson", "learned", "turns out", "resolved",
        "changed to", "switched from", "instead of",
        "the solution", "works because", "doesn't work because",
        "key insight", "important:", "note:", "found that",
        "the approach", "architecture", "pattern",
    ]
    findings = []
    seen = set()
    for block in assistant_blocks:
        for sentence in block.replace("\n", " ").split(". "):
            sentence_lower = sentence.lower().strip()
            if any(kw in sentence_lower for kw in keywords) and len(sentence) > 30:
                clean = sentence.strip()[:250]
                # Dedupe by first 60 chars
                key = clean[:60].lower()
                if key not in seen:
                    seen.add(key)
                    findings.append(clean)
    return findings[:12]


def summarize_tool_pairs(pairs: list[dict]) -> str:
    """Create a concise summary of recent tool call/result pairs.

    This preserves the semantic meaning of tool interactions that would
    break if a call got separated from its result during compression.
    """
    if not pairs:
        return ""

    lines = []
    for p in pairs[-15:]:  # Last 15 pairs max
        call = p["call"]
        result = p["result"]
        name = call["name"]
        inp = call.get("input", "")
        was_error = result.get("is_error", False)
        status = "ERR" if was_error else "OK"

        if inp:
            lines.append(f"  {name}({inp}) -> {status}")
        else:
            lines.append(f"  {name}() -> {status}")

    return "\n".join(lines)


def main():
    stdin_data = sys.stdin.read()
    transcript_path = None
    session_id = os.environ.get("CLAUDE_SESSION_ID", "unknown")

    try:
        hook_input = json.loads(stdin_data)
        transcript_path = hook_input.get("transcript_path")
    except Exception:
        pass

    now = datetime.now()
    timestamp = now.strftime("%Y-%m-%d %H:%M")

    if not transcript_path:
        print("[PreCompact] No transcript -- skipping", file=sys.stderr)
        sys.exit(0)

    data = parse_transcript(transcript_path)

    # === BUILD WORKING STATE SNAPSHOT ===
    lines = [f"# Working State -- {timestamp} (session {session_id[:8]})"]
    lines.append("_(pre-compaction snapshot -- context about to be compressed)_")

    if data.get("current_goal"):
        lines.append(f"\n## Current Goal\n{data['current_goal']}")

    if data.get("files_in_flight"):
        lines.append("\n## Files In Flight")
        for f in data["files_in_flight"]:
            lines.append(f"- {f}")

    if data.get("assistant_context"):
        lines.append("\n## Recent Context")
        for ctx in data["assistant_context"]:
            lines.append(f"- {ctx[:200]}")

    # Tool-pair integrity report
    if data.get("tool_summary"):
        lines.append(f"\n## Recent Tool Activity ({data['tool_pairs']} pairs, "
                      f"{data['orphan_calls']} orphan calls, "
                      f"{data['orphan_results']} orphan results)")
        lines.append(data["tool_summary"])

    snapshot = "\n".join(lines)

    # === PRE-COMPRESSION FLUSH: Save decisions/lessons separately ===
    decisions = data.get("decisions", [])
    if decisions:
        flush_text = (
            f"## Pre-Compression Flush -- {timestamp} (session {session_id[:8]})\n"
            f"Key findings extracted before context compression:\n"
            + "\n".join(f"- {d}" for d in decisions)
        )
        memory_ingest(
            content=flush_text,
            collection=PERSONAL_COLLECTION,
            metadata={
                "type": "pre_compression_flush",
                "session_id": session_id[:8],
                "date": now.strftime("%Y-%m-%d"),
                "decision_count": len(decisions),
            }
        )
        log_smem_usage("write", PERSONAL_COLLECTION,
                       content_len=len(flush_text),
                       topic="pre_compression_flush",
                       decision_count=len(decisions))
        print(f"[PreCompact] flushed {len(decisions)} decisions/lessons to memory",
              file=sys.stderr)

    # === SAVE WORKING STATE ===
    if data.get("files_in_flight") or data.get("current_goal"):
        memory_ingest(
            content=snapshot,
            collection=PERSONAL_COLLECTION,
            metadata={
                "type": "working_state",
                "session_id": session_id[:8],
                "date": now.strftime("%Y-%m-%d"),
                "tool_pairs": data.get("tool_pairs", 0),
                "orphan_calls": data.get("orphan_calls", 0),
            }
        )
        log_smem_usage("write", PERSONAL_COLLECTION,
                       content_len=len(snapshot), topic="working_state")
        print(f"[PreCompact] working state saved ({len(snapshot)} chars, "
              f"{data.get('tool_pairs', 0)} tool pairs tracked)",
              file=sys.stderr)
    else:
        print("[PreCompact] no significant state to save", file=sys.stderr)

    # === UPDATE BRIEF ===
    if data.get("current_goal"):
        BRIEF_FILE.parent.mkdir(parents=True, exist_ok=True)
        brief = BRIEF_FILE.read_text() if BRIEF_FILE.exists() else ""
        note = f"\n[Compaction at {timestamp} -- goal: {data['current_goal'][:80]}]"
        if note not in brief:
            BRIEF_FILE.write_text(brief.rstrip() + "\n" + note + "\n")

    sys.exit(0)


if __name__ == "__main__":
    main()
