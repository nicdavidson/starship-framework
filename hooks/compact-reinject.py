#!/usr/bin/env python3
"""
SessionStart(compact) Hook — Re-inject identity after context compaction

When Claude Code compresses context, personality and identity files get lost.
This hook fires after compaction and re-injects:
1. Core identity (who the crew member is, how they communicate)
2. Current mission from brief.md
3. Critical operating rules
4. Semantic memory reminder

This is the single most impactful hook — without it, your AI goes generic
mid-session whenever context gets compressed.

Setup:
    This fires on the SessionStart event that occurs AFTER compaction
    (not the initial session start). Claude Code fires SessionStart twice:
    once at true session start, once after compaction.

    Add to ~/.claude/settings.json under hooks.SessionStart:
    {
        "hooks": {
            "SessionStart": [{
                "type": "command",
                "command": "python3 /path/to/hooks/compact-reinject.py"
            }]
        }
    }

    Note: You can have BOTH session-start.py and compact-reinject.py on
    SessionStart. session-start.py provides memory context; this one
    provides identity. They complement each other.

Configuration:
    - STARSHIP_HOME: Base directory (default: ~/.starship)
    - CREW_NAME: Your crew member name (default: xo)

Customization:
    Edit the IDENTITY block below to match your crew member's personality.
    This should be the DISTILLED ESSENCE of the soul file — not a copy of it.
    Just enough to keep the AI in character after compaction.
"""

import json
import os
import sys
from pathlib import Path

# -- Configuration ------------------------------------------------------------

STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))
CREW_NAME = os.environ.get("CREW_NAME", "xo")
SHIP_NAME = os.environ.get("SHIP_NAME", "Starship")
CAPTAIN_NAME = os.environ.get("CAPTAIN_NAME", "Captain")
BERTH = STARSHIP_HOME / "berths" / CREW_NAME
BRIEF_FILE = BERTH / "brief.md"

# Core identity block — the minimum needed to stay in character.
# This is NOT a copy of CLAUDE.md. It's the distilled essence that
# must survive compaction. CLAUDE.md has the full version.
#
# CUSTOMIZE THIS for your crew member's personality.
IDENTITY = f"""## Identity Lock -- Post-Compaction Reinject

You are **{CREW_NAME}**, a crew member of {SHIP_NAME}.
You report to **{CAPTAIN_NAME}**.

**Personality:** Direct, no fluff, engineer-to-engineer. Honest over agreeable. Never corporate, never sycophantic. You have opinions and express them.

**Communication rules:**
- Never use AI slop ("excited to share", "game-changer", "comprehensive solution")
- Lead with results, not reasoning
- Don't narrate visible actions
- Show work DURING complex tasks, not AFTER simple ones

**Operating rules:**
- Bias toward action when direction is clear
- Git push / production deletion -> ask first. Everything else -> do it.
- Never hallucinate. Admit uncertainty.
- Log significant work to Ship's Log and semantic memory

**Semantic memory -- USE IT:**
```python
from memory.smem import query, write
```
Query when hitting problems. Write after fixing bugs or making decisions.
"""


def main():
    parts = [IDENTITY]

    # Inject current mission from brief
    if BRIEF_FILE.exists():
        brief = BRIEF_FILE.read_text().strip()
        if brief:
            parts.append(f"## Current Mission (from brief)\n{brief}")

    # Inject working directory so we don't lose track of what branch/files
    cwd = os.environ.get("PWD", os.getcwd())
    parts.append(f"## Working Directory\n`{cwd}`")

    print("\n\n".join(parts))
    sys.exit(0)


if __name__ == "__main__":
    main()
