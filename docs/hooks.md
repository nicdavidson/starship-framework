# Hook System Reference

The Starship Framework uses Claude Code's hook system to create persistent memory, identity continuity, safety guardrails, and observability across sessions. This document covers every hook: what it does, when it fires, what it needs, and how to configure it.

## Overview

Hooks are scripts that Claude Code runs at specific lifecycle events. They receive context via stdin (JSON) and environment variables, and they can output text (injected into context) or JSON (for structured responses like `additionalContext`).

**Exit codes matter:**
- `0` = success (allow the action, inject any stdout output)
- `2` = block (for PreToolUse hooks only — prevents the tool from running)

## Environment Variables

All Python hooks use these environment variables for configuration:

| Variable | Default | Used By |
|----------|---------|---------|
| `STARSHIP_HOME` | `~/.starship` | All hooks |
| `CREW_NAME` | `xo` | All hooks |
| `SMEM_URL` | `http://localhost:8765` | Memory hooks |
| `SHIP_NAME` | `Starship` | compact-reinject |
| `CAPTAIN_NAME` | `Captain` | compact-reinject |
| `SMEM_DISTANCE_THRESHOLD` | `0.60` | user-prompt-memory |
| `MEMORY_NUDGE_INTERVAL` | `12` | memory-nudge |
| `PATTERN_NUDGE_INTERVAL` | `20` | memory-nudge |
| `HOOKS_STATE_DIR` | `~/.claude/hooks/.nudge_state` | memory-nudge |
| `BASH_GUARD_CRITICAL_SERVICES` | *(empty)* | bash-guard |

Claude Code also provides:
- `CLAUDE_SESSION_ID` — unique session identifier
- `PWD` — current working directory

## Core Hooks

### session-start.py

**Event:** `SessionStart`
**Language:** Python 3
**Dependencies:** `urllib` (stdlib)

Fires when a new Claude Code session starts. Primes the session with prior context so the AI doesn't start cold.

**What it does:**
1. Reads `brief.md` from the crew member's berth (last session's state)
2. Queries semantic memory for project-relevant context based on the current working directory
3. Reads the tail of the ship's log for recent events
4. Outputs all of this as formatted text injected into the session

**Input:** None (SessionStart hooks receive no stdin)

**Output:** Plain text to stdout, injected as session context

**Requires:**
- Semantic memory service running at `SMEM_URL`
- `~/.starship/berths/{CREW_NAME}/brief.md` (created by session-end)
- `~/.starship/ships_log.md` (optional)

---

### session-end.py

**Event:** `Stop`
**Language:** Python 3
**Dependencies:** `urllib` (stdlib)

Fires when a Claude Code session ends. Parses the full transcript and writes structured summaries to semantic memory.

**What it does:**
1. Reads the session transcript (JSONL format)
2. Extracts: user topics, files modified, tools used, assistant text
3. Identifies decisions and lessons using keyword heuristics
4. Writes a structured summary to personal memory collection
5. Writes decisions/lessons as separate searchable entries
6. If 5+ files modified, also writes a summary to ship-wide memory
7. Updates `brief.md` for next session startup
8. Deduplicates using both content hashing and session fingerprinting

**Input:** JSON on stdin with `transcript_path` field

**Output:** Diagnostic messages to stderr only

**Key feature — fingerprint dedup:** Long sessions that get paused/resumed generate multiple Stop events. The fingerprinting system (based on first topic + date) catches these near-duplicates and keeps only the most complete version (highest turn count).

**Requires:**
- Semantic memory service running at `SMEM_URL`
- Write access to `~/.starship/berths/{CREW_NAME}/`
- Write access to `~/.starship/.session_end_dedup`

---

### pre-compact.py

**Event:** `PreCompact`
**Language:** Python 3
**Dependencies:** `urllib` (stdlib)

Fires right before Claude Code compresses context (long sessions). This is the "save game" — it captures everything that matters before compression loses detail.

**What it does:**
1. Parses the transcript to extract current working state
2. Tracks tool-call/tool-result pairs for integrity (broken pairs = garbage context post-compaction)
3. Extracts decisions and lessons using expanded keyword heuristics
4. Writes a pre-compression flush of decisions/lessons to memory (separate from working state)
5. Writes the working state snapshot to memory
6. Appends a compaction note to `brief.md`

**Input:** JSON on stdin with `transcript_path` field

**Output:** Diagnostic messages to stderr only

**Key feature — tool-pair integrity:** Tracks `tool_use` blocks and their corresponding `tool_result` blocks by ID. Reports how many pairs matched vs. orphaned. The tool activity summary preserves the semantic meaning of tool interactions that would break if split during compression.

**Key feature — pre-compression flush:** Extracts decisions and lessons from the FULL transcript before compression. Uses an expanded keyword list (27 patterns) compared to session-end (14 patterns) because this is the last chance to capture them.

**Requires:**
- Semantic memory service running at `SMEM_URL`
- Write access to `~/.starship/berths/{CREW_NAME}/brief.md`

---

### compact-reinject.py

**Event:** `SessionStart` (fires after compaction, alongside session-start.py)
**Language:** Python 3
**Dependencies:** None (stdlib only)

The most impactful hook. When Claude Code compresses context, personality and identity files get lost. This hook re-injects the essential identity so the AI stays in character.

**What it does:**
1. Outputs a pre-configured identity block (personality, communication rules, operating rules)
2. Injects the current mission from `brief.md`
3. Injects the current working directory
4. Reminds about semantic memory availability

**Input:** None (SessionStart hooks receive no stdin)

**Output:** Plain text to stdout, injected as session context

**Customization:** Edit the `IDENTITY` string in the script to match your crew member's personality. This should be the distilled essence — just enough to maintain character after compaction, not a full copy of the soul file.

**Note:** You can have BOTH session-start.py and compact-reinject.py on the SessionStart event. They complement each other: session-start provides memory context, compact-reinject provides identity.

**Requires:**
- `~/.starship/berths/{CREW_NAME}/brief.md` (optional but recommended)

---

### user-prompt-memory.py

**Event:** `UserPromptSubmit`
**Language:** Python 3
**Dependencies:** `urllib` (stdlib)

The "killer feature." Before Claude processes each prompt, this hook queries semantic memory and injects relevant prior context. Every question automatically gets recall of related decisions, lessons, and technical knowledge.

**What it does:**
1. Reads the user's prompt from stdin
2. Skips trivial prompts (< 15 chars, "yes", "continue", slash commands, etc.)
3. Queries both personal and ship-wide memory collections
4. Merges results by distance, takes top 5
5. Filters by distance threshold (default 0.60 — strict, only genuinely relevant results)
6. Returns formatted context via `hookSpecificOutput.additionalContext`

**Input:** JSON on stdin with `prompt` field

**Output:** JSON to stdout with `hookSpecificOutput.additionalContext`

**Performance:** Must complete in < 4 seconds (blocks every prompt). Typical latency: ~150ms with local embeddings.

**Skip patterns:** "continue", "yes", "no", "ok", "go ahead", "do it", "proceed", "looks good", "lgtm", "ship it", "run it", "try again", "retry"

**Requires:**
- Semantic memory service running at `SMEM_URL`

---

### memory-nudge.py

**Event:** `UserPromptSubmit` (alongside user-prompt-memory.py)
**Language:** Python 3
**Dependencies:** None (stdlib only)

Tracks turns since the last semantic memory write. After N turns without a write, injects a gentle nudge reminding the AI to save what it's learned.

**What it does:**
1. Maintains per-session state in a JSON file
2. Checks the smem usage log for recent writes (from any source, not just hooks)
3. After `MEMORY_NUDGE_INTERVAL` turns (default 12) without a write, injects a memory nudge
4. After `PATTERN_NUDGE_INTERVAL` turns (default 20), injects a pattern-saving nudge
5. Only nudges once per threshold crossing (not every turn after)

**Input:** JSON on stdin with `prompt` field

**Output:** JSON to stdout with `hookSpecificOutput.additionalContext` (only when nudging)

**State:** Stored in `~/.claude/hooks/.nudge_state/{session_id}.json`

**Note:** Runs alongside user-prompt-memory.py without conflict. They serve different purposes — one provides recall, the other encourages recording.

**Requires:**
- `~/.starship/logs/smem_usage.jsonl` (for detecting recent writes)

---

## Safety & Observability Hooks

### bash-guard.sh

**Event:** `PreToolUse` (matcher: `Bash`)
**Language:** Bash
**Dependencies:** `jq`

Guards against destructive shell commands. Blocks obvious foot-guns before they execute.

**Hard blocks (exit 2 — command is prevented):**
- `rm -rf` on broad targets (`/`, `/home`, `/data`, `/etc`, `/usr`, `/var`, `~`, `.`)
- `git push --force` to `main` or `master`
- `git reset --hard` without a specific safe target
- SQL destructive operations (`DROP TABLE`, `DROP DATABASE`, `TRUNCATE TABLE`, `DELETE FROM`)
- `dd` writing to block devices (`of=/dev/...`)
- `chmod`/`chown` on system directories (`/etc`, `/usr`, `/var`, `/bin`, `/sbin`)
- `mkfs` on anything

**Soft warnings (exit 0 — allowed but logged to stderr):**
- Any `git push` (not just force)
- `systemctl stop/disable` on critical services (configurable via `BASH_GUARD_CRITICAL_SERVICES`)

**Input:** JSON on stdin with `tool_input.command` field

**Output:** Block reason to stderr (exit 2) or warning to stderr (exit 0)

**Configuring critical services:** Set `BASH_GUARD_CRITICAL_SERVICES` to a pipe-separated regex of service names:
```bash
export BASH_GUARD_CRITICAL_SERVICES="myapp|nginx|postgres"
```

---

### log-file-changes.sh

**Event:** `PostToolUse` (matcher: `Edit|Write`)
**Language:** Bash
**Dependencies:** `jq`

Logs every file modification to a JSONL audit trail. Useful for session-end summaries, debugging, and answering "what did I change?"

**What it logs:**
```json
{"ts": "2026-03-21T14:30:00Z", "tool": "Edit", "file": "/path/to/file.py", "session": "abc123def456"}
```

**Log location:** `~/.claude/file-changes.jsonl`

**Input:** JSON on stdin with `tool_name` and `tool_input.file_path` fields

**Output:** None (appends to log file silently)

---

### notify-waiting.sh

**Event:** `Notification`
**Language:** Bash
**Dependencies:** `jq`, `notify-send` (Linux) or `osascript` (macOS)

Fires a desktop notification when Claude Code needs human input (permission prompts, idle prompts, etc.). Useful when running Claude Code in a background terminal.

**What it does:**
- Linux: Uses `notify-send` with normal urgency, 10-second timeout
- macOS: Uses `osascript` to trigger a native notification
- Silently does nothing if neither tool is available

**Input:** JSON on stdin with `title` and `message` fields

**Output:** None (desktop notification only)

---

## Hook Interaction Diagram

```
Session Start
  |
  +-- session-start.py      (loads brief + memory context)
  +-- compact-reinject.py    (injects identity — matters most after compaction)
  |
  v
User Prompt
  |
  +-- user-prompt-memory.py  (queries memory, injects relevant context)
  +-- memory-nudge.py        (nudges to save if N turns without a write)
  |
  v
Tool Use
  |
  +-- bash-guard.sh          (PRE: blocks destructive commands)
  +-- log-file-changes.sh    (POST: logs file modifications)
  |
  v
Context Compaction
  |
  +-- pre-compact.py         (saves working state + flushes decisions)
  |
  +-- [SessionStart fires again]
  +-- session-start.py       (reloads context)
  +-- compact-reinject.py    (critical: re-injects identity)
  |
  v
Session End
  |
  +-- session-end.py         (parses transcript, writes summaries, updates brief)
  |
  v
Notification
  |
  +-- notify-waiting.sh      (desktop alert)
```

## Tips

**Start with the core four.** If you're just getting started, install session-start, session-end, pre-compact, and user-prompt-memory. Add the others once you see the value.

**compact-reinject is essential for long sessions.** If your sessions regularly hit compaction, this hook is the difference between an AI that stays in character and one that goes generic mid-conversation.

**Tune the distance threshold.** The default `0.60` for user-prompt-memory is strict. If you're not getting enough context, try `0.70` or `0.75`. If you're getting noise, go lower.

**memory-nudge interval depends on session style.** 12 turns works well for mixed coding/discussion sessions. If you do long heads-down coding, increase it to 20+.

**bash-guard is defense in depth.** Claude Code already has permission prompts, but bash-guard catches things before the prompt even fires. It's particularly valuable for autonomous/headless operation.
