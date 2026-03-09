#!/usr/bin/env python3
"""
UserPromptSubmit Hook — Semantic memory injection per-prompt

Fires before Claude processes each user prompt. Queries semantic memory
with the user's prompt text and returns relevant context as additionalContext
so Claude has prior knowledge without manually querying.

This is the killer feature — every prompt gets automatic context from
your entire history of decisions, lessons, and technical knowledge.

Design constraints:
  - Must be FAST (<4s) — blocks every single prompt
  - Skip trivial/short prompts that won't benefit from context
  - Use distance threshold to avoid injecting noise
  - Return JSON with hookSpecificOutput.additionalContext

Setup:
    Add to ~/.claude/settings.json under hooks.UserPromptSubmit:
    {
        "hooks": {
            "UserPromptSubmit": [{
                "type": "command",
                "command": "python3 /path/to/hooks/user-prompt-memory.py"
            }]
        }
    }
"""

import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

# ── Configuration ────────────────────────────────────────────────────────────

SMEM_URL = os.environ.get("SMEM_URL", "http://localhost:8765")
STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))
CREW_NAME = os.environ.get("CREW_NAME", "xo")
USAGE_LOG = STARSHIP_HOME / "logs" / "smem_usage.jsonl"

# Collections to query — order matters (personal first, then ship-wide)
COLLECTIONS = [f"memory_{CREW_NAME}", "memory_ship"]

# Relevance threshold — lower = stricter (0.0 = exact match, 1.0 = anything)
# 0.60 is strict — only returns genuinely relevant results
DISTANCE_THRESHOLD = float(os.environ.get("SMEM_DISTANCE_THRESHOLD", "0.60"))

# Prompts shorter than this are likely commands, not real questions
MIN_PROMPT_LENGTH = 15

# Skip prompts that are just commands or continuations
SKIP_PATTERNS = {
    "continue", "continue.", "yes", "no", "ok", "okay", "y", "n",
    "go ahead", "do it", "proceed", "looks good", "lgtm", "ship it",
    "run it", "try again", "retry",
}


def memory_query(query: str, collection: str, top_k: int = 3) -> list:
    try:
        payload = json.dumps({
            "query": query,
            "collection": collection,
            "top_k": top_k,
        }).encode()
        req = urllib.request.Request(
            f"{SMEM_URL}/query",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4) as resp:
            return json.loads(resp.read()).get("results", [])
    except Exception:
        return []


def log_usage(action: str, collection: str, latency_ms: float, **extra):
    try:
        USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now().isoformat(),
            "action": action,
            "collection": collection,
            "latency_ms": round(latency_ms, 1),
            "caller": "hook:user-prompt",
            "session": os.environ.get("CLAUDE_SESSION_ID", "unknown"),
            **extra,
        }
        with open(USAGE_LOG, "a") as f:
            f.write(json.dumps(entry, default=str) + "\n")
    except Exception:
        pass


def format_results(results: list, max_chars: int = 1200) -> str:
    """Format smem results into a compact context block."""
    snippets = []
    total = 0
    for r in results:
        content = r.get("content", "").strip()
        dist = r.get("distance", 1.0)
        col = r.get("collection", "")
        if content and dist < DISTANCE_THRESHOLD and len(content) > 30:
            snippet = content[:400]
            if total + len(snippet) > max_chars:
                break
            col_tag = f" [{col}]" if col else ""
            snippets.append(f"- {snippet}{col_tag}")
            total += len(snippet)
    return "\n\n".join(snippets)


def main():
    try:
        hook_input = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    prompt = hook_input.get("prompt", "").strip()

    # Skip trivial prompts
    if len(prompt) < MIN_PROMPT_LENGTH:
        sys.exit(0)
    if prompt.lower().rstrip(".!") in SKIP_PATTERNS:
        sys.exit(0)
    if prompt.startswith("!") or prompt.startswith("/"):
        sys.exit(0)

    t0 = time.time()

    # Query all collections
    query_text = prompt[:300]
    all_results = []

    for col in COLLECTIONS:
        results = memory_query(query_text, col, top_k=3)
        for r in results:
            r["collection"] = col
            all_results.append(r)

    # Merge by distance, take top 5
    all_results.sort(key=lambda x: x.get("distance", 999))
    top = all_results[:5]

    latency = (time.time() - t0) * 1000
    context = format_results(top)

    if context:
        log_usage("query_all", ",".join(COLLECTIONS), latency,
                  question=query_text[:200], result_count=len(top),
                  top_distance=top[0]["distance"] if top else None)

        output = {
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": f"[Semantic Memory — relevant prior context]\n{context}",
            }
        }
        json.dump(output, sys.stdout)
    else:
        log_usage("query_all", ",".join(COLLECTIONS), latency,
                  question=query_text[:200], result_count=0, skipped="no_relevant_results")

    sys.exit(0)


if __name__ == "__main__":
    main()
