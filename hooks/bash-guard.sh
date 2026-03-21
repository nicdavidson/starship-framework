#!/bin/bash
# PreToolUse(Bash) Hook — Guard against destructive commands
#
# Blocks dangerous shell commands BEFORE execution.
# Exit 0 = allow, Exit 2 = block (reason goes to Claude as feedback).
#
# This is a safety net, not a cage. It catches obvious foot-guns:
# - rm -rf with broad targets
# - git push --force to main/master
# - git reset --hard
# - DROP TABLE / DROP DATABASE
# - dd writing to block devices
# - chmod/chown on system dirs
#
# Setup:
#   Add to ~/.claude/settings.json under hooks.PreToolUse:
#   {
#       "hooks": {
#           "PreToolUse": [{
#               "type": "command",
#               "command": "bash /path/to/hooks/bash-guard.sh",
#               "matcher": "Bash"
#           }]
#       }
#   }

INPUT=$(cat)
COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty')

if [ -z "$COMMAND" ]; then
    exit 0
fi

# Normalize: lowercase for pattern matching
CMD_LOWER=$(echo "$COMMAND" | tr '[:upper:]' '[:lower:]')

# === HARD BLOCKS (always deny) ===

# rm -rf on broad targets (/, /home, /data, ~, .)
if echo "$CMD_LOWER" | grep -qE 'rm\s+(-[a-z]*r[a-z]*f|--recursive)\s+(/|/home|/data|/etc|/usr|/var|\~|\.\s|\./)'; then
    echo "BLOCKED: rm -rf on broad target. Specify exact paths." >&2
    exit 2
fi

# git push --force to main/master
if echo "$CMD_LOWER" | grep -qE 'git\s+push\s+.*--force.*\s+(main|master)'; then
    echo "BLOCKED: Force push to main/master. This destroys remote history." >&2
    exit 2
fi
if echo "$CMD_LOWER" | grep -qE 'git\s+push\s+-f\s+.*\s+(main|master)'; then
    echo "BLOCKED: Force push to main/master." >&2
    exit 2
fi

# git reset --hard (without a specific commit ref following it tends to be destructive)
if echo "$CMD_LOWER" | grep -qE 'git\s+reset\s+--hard\s*(origin|HEAD~|$)'; then
    echo "BLOCKED: git reset --hard is destructive. Use git stash or specify a safe target." >&2
    exit 2
fi

# SQL destructive operations
if echo "$CMD_LOWER" | grep -qE '(drop\s+table|drop\s+database|truncate\s+table|delete\s+from)\s'; then
    echo "BLOCKED: Destructive SQL operation. Confirm with the operator before running." >&2
    exit 2
fi

# dd to block devices
if echo "$CMD_LOWER" | grep -qE 'dd\s+.*of=/dev/'; then
    echo "BLOCKED: dd to block device. This can destroy data." >&2
    exit 2
fi

# chmod/chown on system directories
if echo "$CMD_LOWER" | grep -qE '(chmod|chown)\s+(-R\s+)?[0-9]*\s+(/etc|/usr|/var|/bin|/sbin)'; then
    echo "BLOCKED: Recursive permission change on system directory." >&2
    exit 2
fi

# mkfs on anything
if echo "$CMD_LOWER" | grep -qE 'mkfs'; then
    echo "BLOCKED: Formatting a filesystem. Confirm with the operator." >&2
    exit 2
fi

# === SOFT WARNINGS (allow but log) ===

# git push (any) — just log it, don't block
if echo "$CMD_LOWER" | grep -qE 'git\s+push'; then
    echo "[bash-guard] git push detected — ensure operator approved" >&2
fi

# systemctl stop/disable on services — configurable list
# Add your critical service names here
CRITICAL_SERVICES="${BASH_GUARD_CRITICAL_SERVICES:-}"
if [ -n "$CRITICAL_SERVICES" ]; then
    if echo "$CMD_LOWER" | grep -qE "systemctl\s+(stop|disable)\s+($CRITICAL_SERVICES)"; then
        echo "[bash-guard] stopping critical service — ensure this is intentional" >&2
    fi
fi

exit 0
