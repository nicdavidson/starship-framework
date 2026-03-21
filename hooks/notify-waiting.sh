#!/bin/bash
# Notification Hook — Desktop alert when Claude Code needs input
#
# Fires on: Notification event (permission_prompt, idle_prompt, etc.)
# Uses notify-send on Linux, osascript on macOS.
#
# Setup:
#   Add to ~/.claude/settings.json under hooks.Notification:
#   {
#       "hooks": {
#           "Notification": [{
#               "type": "command",
#               "command": "bash /path/to/hooks/notify-waiting.sh"
#           }]
#       }
#   }

INPUT=$(cat)
TITLE=$(echo "$INPUT" | jq -r '.title // "Claude Code"')
MESSAGE=$(echo "$INPUT" | jq -r '.message // "Needs your attention"')

# Desktop notification — Linux (notify-send) or macOS (osascript)
if command -v notify-send &>/dev/null; then
    notify-send --urgency=normal --expire-time=10000 "$TITLE" "$MESSAGE" 2>/dev/null
elif command -v osascript &>/dev/null; then
    osascript -e "display notification \"$MESSAGE\" with title \"$TITLE\"" 2>/dev/null
fi

exit 0
