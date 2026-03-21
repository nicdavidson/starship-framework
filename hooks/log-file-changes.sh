#!/bin/bash
# PostToolUse(Edit|Write) Hook — Log file modifications
#
# Appends each file edit/write to a session log. Useful for:
# - Audit trail of what changed
# - Session-end summaries
# - Debugging "what did I break?"
#
# Log format: JSONL at ~/.claude/file-changes.jsonl
#
# Setup:
#   Add to ~/.claude/settings.json under hooks.PostToolUse:
#   {
#       "hooks": {
#           "PostToolUse": [{
#               "type": "command",
#               "command": "bash /path/to/hooks/log-file-changes.sh",
#               "matcher": "Edit|Write"
#           }]
#       }
#   }

INPUT=$(cat)
TOOL=$(echo "$INPUT" | jq -r '.tool_name // empty')
FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // empty')
SESSION_ID="${CLAUDE_SESSION_ID:-unknown}"

if [ -z "$FILE_PATH" ]; then
    exit 0
fi

LOG_FILE="$HOME/.claude/file-changes.jsonl"

# Build JSON entry
jq -n \
    --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --arg tool "$TOOL" \
    --arg file "$FILE_PATH" \
    --arg session "${SESSION_ID:0:12}" \
    '{ts: $ts, tool: $tool, file: $file, session: $session}' \
    >> "$LOG_FILE"

exit 0
