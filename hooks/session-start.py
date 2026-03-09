#!/usr/bin/env python3
"""
SessionStart Hook — Context priming for crew sessions

Fires when a new Claude Code session starts. Queries semantic memory
for relevant context so the session starts warm with prior knowledge.

Setup:
    Add to ~/.claude/settings.json under hooks.SessionStart:
    {
        "hooks": {
            "SessionStart": [{
                "type": "command",
                "command": "python3 /path/to/hooks/session-start.py"
            }]
        }
    }

Configuration:
    Set these environment variables or edit the defaults below:
    - STARSHIP_HOME: Base directory (default: ~/.starship)
    - CREW_NAME: Your crew member name (default: xo)
    - SMEM_URL: Semantic memory service URL (default: http://localhost:8765)
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import urllib.request

# ── Configuration ────────────────────────────────────────────────────────────
# Override these with environment variables or edit directly.

SMEM_URL = os.environ.get("SMEM_URL", "http://localhost:8765")
STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))
CREW_NAME = os.environ.get("CREW_NAME", "xo")
BERTH = STARSHIP_HOME / "berths" / CREW_NAME
BRIEF_FILE = BERTH / "brief.md"
SHIPS_LOG = STARSHIP_HOME / "ships_log.md"
USAGE_LOG = STARSHIP_HOME / "logs" / "smem_usage.jsonl"

# Collections to query — personal + ship-wide
PERSONAL_COLLECTION = f"memory_{CREW_NAME}"
SHIP_COLLECTION = "memory_ship"


def memory_query(query: str, collection: str, top_k: int = 3) -> list:
    try:
        payload = json.dumps({
            "query": query,
            "collection": collection,
            "top_k": top_k
        }).encode()
        req = urllib.request.Request(
            f"{SMEM_URL}/query",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            result = json.loads(resp.read())
            return result.get("results", [])
    except Exception as e:
        print(f"[SessionStart] memory query failed: {e}", file=sys.stderr)
        return []


def log_smem_usage(action: str, collection: str, **extra):
    USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now().isoformat(),
        "action": action,
        "collection": collection,
        "latency_ms": 0,
        "caller": "hook:session-start",
        "session": "startup",
        **extra,
    }
    with open(USAGE_LOG, "a") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def get_recent_ships_log(lines: int = 30) -> str:
    if not SHIPS_LOG.exists():
        return ""
    content = SHIPS_LOG.read_text(errors="replace")
    return "\n".join(content.splitlines()[-lines:])


def main():
    parts = []
    cwd = os.environ.get("PWD", os.getcwd())

    # 1. Brief — what was I doing last?
    if BRIEF_FILE.exists():
        brief = BRIEF_FILE.read_text().strip()
        if brief and "CURRENT MISSION" in brief:
            parts.append(f"## Last Session Brief\n{brief}")

    # 2. Project-relevant memory — query based on CWD
    cwd_name = Path(cwd).name
    project_query = f"working on {cwd_name} project files decisions"
    results = memory_query(project_query, PERSONAL_COLLECTION, top_k=3)
    if results:
        snippets = []
        for r in results:
            content = r.get("content", "").strip()
            dist = r.get("distance", 1.0)
            if content and dist < 0.8 and len(content) > 30:
                snippets.append(content[:300])
        if snippets:
            parts.append(f"## Recent Memory ({PERSONAL_COLLECTION})\n" + "\n\n".join(snippets))
            log_smem_usage("query", PERSONAL_COLLECTION, question=project_query, result_count=len(snippets))

    # 3. Ship's log tail
    log_tail = get_recent_ships_log(25)
    if log_tail:
        parts.append(f"## Ship's Log (recent)\n{log_tail}")

    if parts:
        output = "\n\n---\n\n".join(parts)
        print(output)
        print(f"[SessionStart] context loaded ({len(parts)} sections)", file=sys.stderr)
    else:
        print("[SessionStart] no prior context found", file=sys.stderr)

    sys.exit(0)


if __name__ == "__main__":
    main()
