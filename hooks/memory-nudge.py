#!/usr/bin/env python3
"""
Memory Nudge Hook — Periodic reminder to save learnings

Fires on UserPromptSubmit and tracks turns since last semantic memory write.
After N turns without a write, injects a gentle nudge into additionalContext
reminding the agent to save what it's learned.

State tracked via a simple JSON file per session. Resets when a smem write
is detected in the usage log.

Design:
  - Runs ALONGSIDE user-prompt-memory.py (separate hook)
  - Checks smem usage log for recent writes (not just our own calls)
  - Nudge interval: configurable, default 12 turns
  - Pattern nudge: after 20 turns of tool-heavy work without a skill/memory save
  - Only fires once per threshold crossing (not every turn after)

Setup:
    Add to ~/.claude/settings.json under hooks.UserPromptSubmit:
    {
        "hooks": {
            "UserPromptSubmit": [{
                "type": "command",
                "command": "python3 /path/to/hooks/memory-nudge.py"
            }]
        }
    }

    Note: You can have BOTH user-prompt-memory.py and memory-nudge.py on
    UserPromptSubmit. They serve different purposes and don't conflict.

Configuration:
    - STARSHIP_HOME: Base directory (default: ~/.starship)
    - MEMORY_NUDGE_INTERVAL: Turns between nudges (default: 12)
    - PATTERN_NUDGE_INTERVAL: Turns for pattern nudge (default: 20)
"""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# -- Configuration ------------------------------------------------------------

STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))
HOOKS_DIR = Path(os.environ.get("HOOKS_STATE_DIR", str(Path.home() / ".claude/hooks/.nudge_state")))
USAGE_LOG = STARSHIP_HOME / "logs" / "smem_usage.jsonl"

# Nudge fires after this many turns without a memory write
MEMORY_NUDGE_INTERVAL = int(os.environ.get("MEMORY_NUDGE_INTERVAL", "12"))

# After this many turns of heavy tool use, suggest saving a reusable pattern
PATTERN_NUDGE_INTERVAL = int(os.environ.get("PATTERN_NUDGE_INTERVAL", "20"))

MEMORY_NUDGE_TEXT = (
    "[Memory Nudge] You've been working for a while without saving to semantic memory. "
    "If you've learned something reusable -- a bug fix, an architectural decision, a pattern, "
    "a lesson -- write it to memory now so future-you doesn't have to re-derive it. "
    "Use: write('what you learned', topic='...', tags=[...]) via smem."
)

PATTERN_NUDGE_TEXT = (
    "[Pattern Nudge] This has been a long working session with significant tool use. "
    "If you've discovered a reusable workflow, multi-step procedure, or debugging pattern, "
    "consider writing it as a structured entry in semantic memory so it's searchable later."
)


def get_session_id() -> str:
    return os.environ.get("CLAUDE_SESSION_ID", "unknown")[:16]


def get_state_path() -> Path:
    HOOKS_DIR.mkdir(parents=True, exist_ok=True)
    return HOOKS_DIR / f"{get_session_id()}.json"


def load_state() -> dict:
    path = get_state_path()
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return {
        "turns": 0,
        "last_nudge_turn": 0,
        "last_pattern_nudge_turn": 0,
        "last_write_ts": None,
        "session_start": datetime.now().isoformat(),
    }


def save_state(state: dict):
    get_state_path().write_text(json.dumps(state, default=str))


def check_recent_writes(since_ts: str | None) -> bool:
    """Check if there have been smem writes since the given timestamp."""
    if not USAGE_LOG.exists() or not since_ts:
        return False

    try:
        since_dt = datetime.fromisoformat(since_ts)
    except Exception:
        return False

    session_id = get_session_id()

    # Read last 200 lines of usage log (don't scan entire history)
    lines = USAGE_LOG.read_text(errors="replace").strip().split("\n")
    for line in lines[-200:]:
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except Exception:
            continue

        if entry.get("action") != "write":
            continue

        entry_ts = entry.get("ts", "")
        try:
            if datetime.fromisoformat(entry_ts) > since_dt:
                # Check if it's from this session or from the agent (not just hooks)
                caller = entry.get("caller", "")
                if caller not in ("hook:session-end", "hook:pre-compact"):
                    return True
        except Exception:
            continue

    return False


def main():
    try:
        hook_input = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    prompt = hook_input.get("prompt", "").strip()

    # Skip trivial prompts
    if len(prompt) < 10:
        sys.exit(0)

    state = load_state()
    state["turns"] += 1
    turn = state["turns"]

    # Check if there have been writes since our last check
    if check_recent_writes(state.get("last_write_ts")):
        state["last_write_ts"] = datetime.now().isoformat()
        state["last_nudge_turn"] = turn
        state["last_pattern_nudge_turn"] = turn
        save_state(state)
        sys.exit(0)

    # Update last_write_ts if not set
    if not state.get("last_write_ts"):
        state["last_write_ts"] = state.get("session_start", datetime.now().isoformat())

    nudge_parts = []

    # Memory nudge: N turns since last write
    turns_since_nudge = turn - state["last_nudge_turn"]
    if turns_since_nudge >= MEMORY_NUDGE_INTERVAL:
        nudge_parts.append(MEMORY_NUDGE_TEXT)
        state["last_nudge_turn"] = turn

    # Pattern nudge: longer interval for workflow patterns
    turns_since_pattern = turn - state["last_pattern_nudge_turn"]
    if turns_since_pattern >= PATTERN_NUDGE_INTERVAL:
        nudge_parts.append(PATTERN_NUDGE_TEXT)
        state["last_pattern_nudge_turn"] = turn

    save_state(state)

    if nudge_parts:
        output = {
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": "\n\n".join(nudge_parts),
            }
        }
        json.dump(output, sys.stdout)

    sys.exit(0)


if __name__ == "__main__":
    main()
