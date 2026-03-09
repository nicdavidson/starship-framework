#!/usr/bin/env bash
#
# Starship Framework Setup
# ========================
# Initializes a new Starship installation.
#
# Usage:
#   ./setup.sh                    # Interactive setup
#   ./setup.sh --non-interactive  # Use defaults / env vars
#
# This creates:
#   - $STARSHIP_HOME directory structure
#   - Ship's log
#   - .env file with configuration
#   - XO (first officer) berth
#   - Symlinks to hook scripts
#
set -euo pipefail

# ── Defaults ─────────────────────────────────────────────────────────────────

DEFAULT_STARSHIP_HOME="$HOME/.starship"
DEFAULT_SHIP_NAME="Starship"
DEFAULT_XO_NAME="xo"
DEFAULT_CAPTAIN_NAME="Captain"
FRAMEWORK_DIR="$(cd "$(dirname "$0")" && pwd)"

# ── Input ────────────────────────────────────────────────────────────────────

if [[ "${1:-}" == "--non-interactive" ]]; then
    STARSHIP_HOME="${STARSHIP_HOME:-$DEFAULT_STARSHIP_HOME}"
    SHIP_NAME="${SHIP_NAME:-$DEFAULT_SHIP_NAME}"
    XO_NAME="${XO_NAME:-$DEFAULT_XO_NAME}"
    CAPTAIN_NAME="${CAPTAIN_NAME:-$DEFAULT_CAPTAIN_NAME}"
else
    echo "=== Starship Framework Setup ==="
    echo ""

    read -rp "Starship home directory [$DEFAULT_STARSHIP_HOME]: " STARSHIP_HOME
    STARSHIP_HOME="${STARSHIP_HOME:-$DEFAULT_STARSHIP_HOME}"

    read -rp "Ship name [$DEFAULT_SHIP_NAME]: " SHIP_NAME
    SHIP_NAME="${SHIP_NAME:-$DEFAULT_SHIP_NAME}"

    read -rp "XO (first officer) name [$DEFAULT_XO_NAME]: " XO_NAME
    XO_NAME="${XO_NAME:-$DEFAULT_XO_NAME}"

    read -rp "Captain's name [$DEFAULT_CAPTAIN_NAME]: " CAPTAIN_NAME
    CAPTAIN_NAME="${CAPTAIN_NAME:-$DEFAULT_CAPTAIN_NAME}"
fi

echo ""
echo "Setting up $SHIP_NAME at $STARSHIP_HOME..."
echo ""

# ── Directory Structure ──────────────────────────────────────────────────────

mkdir -p "$STARSHIP_HOME"/{berths,comms,inbox,logs,bin}
echo "  + Directory structure created"

# ── .env ─────────────────────────────────────────────────────────────────────

ENV_FILE="$STARSHIP_HOME/.env"
if [[ ! -f "$ENV_FILE" ]]; then
    cat > "$ENV_FILE" << EOF
# Starship Configuration
SHIP_NAME=$SHIP_NAME
STARSHIP_HOME=$STARSHIP_HOME
CREW_NAME=$XO_NAME
CAPTAIN_NAME=$CAPTAIN_NAME

# Semantic Memory Service
SMEM_URL=http://localhost:8765

# Telegram (optional — for Captain notifications)
# TELEGRAM_BOT_TOKEN=
# TELEGRAM_CHAT_ID=

# Matrix (optional — for multi-agent crew communication)
# MATRIX_HOMESERVER=https://your-matrix-server.com
# MATRIX_DOMAIN=your-matrix-server.com
# MATRIX_CAPTAIN_ID=@captain:your-matrix-server.com
# MATRIX_XO_PASSWORD=
# MATRIX_ADMIN_TOKEN=
EOF
    echo "  + .env created (edit this with your configuration)"
else
    echo "  ~ .env already exists, skipping"
fi

# ── Ship's Log ───────────────────────────────────────────────────────────────

LOG_FILE="$STARSHIP_HOME/ships_log.md"
if [[ ! -f "$LOG_FILE" ]]; then
    DATE=$(date +%Y-%m-%d)
    TIME=$(date +%H:%M)
    cat > "$LOG_FILE" << EOF
# $SHIP_NAME — Ship's Log

Official chronological record of all ship events.

---

## $DATE

### $TIME - Ship Commissioned

$SHIP_NAME is online. Framework installed, XO ${XO_NAME^} standing by.

**Impact:** Ship-wide. The beginning.
**Logged by:** setup.sh
EOF
    echo "  + Ship's log created"
else
    echo "  ~ Ship's log already exists, skipping"
fi

# ── Policies & Chain of Command ──────────────────────────────────────────────

# Copy templates and do variable substitution
for tpl in "$FRAMEWORK_DIR"/crew/*.template; do
    if [[ -f "$tpl" ]]; then
        basename=$(basename "$tpl" .template)
        dest="$STARSHIP_HOME/$basename"
        if [[ ! -f "$dest" ]]; then
            sed -e "s/{{SHIP_NAME}}/$SHIP_NAME/g" \
                -e "s/{{CAPTAIN_NAME}}/$CAPTAIN_NAME/g" \
                -e "s/{{XO_NAME}}/${XO_NAME^}/g" \
                -e "s/{{XO_NAME_LOWER}}/$XO_NAME/g" \
                -e "s|{{STARSHIP_HOME}}|$STARSHIP_HOME|g" \
                -e "s/{{DATE}}/$(date +%Y-%m-%d)/g" \
                "$tpl" > "$dest"
            echo "  + $basename created"
        else
            echo "  ~ $basename already exists, skipping"
        fi
    fi
done

# ── XO Berth ─────────────────────────────────────────────────────────────────

XO_BERTH="$STARSHIP_HOME/berths/$XO_NAME"
mkdir -p "$XO_BERTH/journal/templates"

# Copy journal templates
for tpl in "$FRAMEWORK_DIR"/crew/berth-template/journal/templates/*.md; do
    if [[ -f "$tpl" ]]; then
        dest="$XO_BERTH/journal/templates/$(basename "$tpl")"
        if [[ ! -f "$dest" ]]; then
            cp "$tpl" "$dest"
        fi
    fi
done

# Create XO soul.md stub if it doesn't exist
if [[ ! -f "$XO_BERTH/soul.md" ]]; then
    sed -e "s/{{CREW_NAME}}/${XO_NAME^}/g" \
        -e "s/{{ROLE}}/Executive Officer (XO)/g" \
        -e "s/{{DEPARTMENT}}/Command/g" \
        -e "s/{{SHIP_NAME}}/$SHIP_NAME/g" \
        -e "s/{{DATE}}/$(date +%Y-%m-%d)/g" \
        "$FRAMEWORK_DIR/crew/berth-template/soul.md.template" > "$XO_BERTH/soul.md"
    echo "  + XO soul.md created (FILL THIS IN — this is where personality lives)"
fi

# Create XO memory.md stub
if [[ ! -f "$XO_BERTH/memory.md" ]]; then
    sed -e "s/{{CREW_NAME}}/${XO_NAME^}/g" \
        -e "s/{{ROLE}}/Executive Officer (XO)/g" \
        -e "s/{{SHIP_NAME}}/$SHIP_NAME/g" \
        -e "s/{{CAPTAIN_NAME}}/$CAPTAIN_NAME/g" \
        -e "s/{{XO_NAME}}/${XO_NAME^}/g" \
        -e "s/{{DATE}}/$(date +%Y-%m-%d)/g" \
        "$FRAMEWORK_DIR/crew/berth-template/memory.md.template" > "$XO_BERTH/memory.md"
    echo "  + XO memory.md created"
fi

# Create XO brief.md
if [[ ! -f "$XO_BERTH/brief.md" ]]; then
    sed -e "s/{{DATE}}/$(date +%Y-%m-%d)/g" \
        "$FRAMEWORK_DIR/crew/berth-template/brief.md.template" > "$XO_BERTH/brief.md"
    echo "  + XO brief.md created"
fi

# Create XO personality_state.json
if [[ ! -f "$XO_BERTH/personality_state.json" ]]; then
    MATRIX_DOMAIN="${MATRIX_DOMAIN:-}"
    DEFAULT_MODEL="${DEFAULT_MODEL:-claude-sonnet-4-5-20250929}"
    sed -e "s/{{CREW_NAME_LOWER}}/$XO_NAME/g" \
        -e "s/{{ROLE}}/Executive Officer (XO)/g" \
        -e "s/{{ROLE_ABBREV}}/XO/g" \
        -e "s/{{DATE}}/$(date +%Y-%m-%d)/g" \
        -e "s/{{HOMESERVER_DOMAIN}}/$MATRIX_DOMAIN/g" \
        -e "s/{{MODEL_ID}}/$DEFAULT_MODEL/g" \
        "$FRAMEWORK_DIR/crew/berth-template/personality_state.json.template" > "$XO_BERTH/personality_state.json"
    echo "  + XO personality_state.json created"
fi

echo "  + XO berth scaffolded at $XO_BERTH"

# ── Copy Framework Scripts ───────────────────────────────────────────────────

# Memory client
cp "$FRAMEWORK_DIR/memory/smem.py" "$STARSHIP_HOME/bin/smem.py" 2>/dev/null || true

# Comms
mkdir -p "$STARSHIP_HOME/comms"
cp "$FRAMEWORK_DIR/comms/bulletin.py" "$STARSHIP_HOME/comms/bulletin.py" 2>/dev/null || true
cp "$FRAMEWORK_DIR/comms/inbox.py" "$STARSHIP_HOME/comms/inbox.py" 2>/dev/null || true
cp "$FRAMEWORK_DIR/comms/tg_notify.py" "$STARSHIP_HOME/comms/tg_notify.py" 2>/dev/null || true
cp "$FRAMEWORK_DIR/comms/tg_mcp_server.py" "$STARSHIP_HOME/comms/tg_mcp_server.py" 2>/dev/null || true

# Onboard script
cp "$FRAMEWORK_DIR/ops/onboard.py" "$STARSHIP_HOME/bin/onboard.py" 2>/dev/null || true
chmod +x "$STARSHIP_HOME/bin/onboard.py" 2>/dev/null || true

echo "  + Framework scripts copied"

# ── Hook Installation Guide ──────────────────────────────────────────────────

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Next steps:"
echo ""
echo "  1. EDIT YOUR XO's SOUL:"
echo "     $XO_BERTH/soul.md"
echo "     This defines who your XO IS. Not a job description — a personality."
echo ""
echo "  2. SET UP SEMANTIC MEMORY (required for hooks):"
echo "     The framework expects a semantic memory service on port 8765."
echo "     See: https://github.com/chroma-core/chroma for an easy vector store."
echo "     Or use any service that accepts POST /query and POST /ingest with JSON."
echo ""
echo "  3. INSTALL CLAUDE CODE HOOKS:"
echo "     Add to ~/.claude/settings.json:"
echo '     {'
echo '       "hooks": {'
echo '         "SessionStart": [{'
echo '           "type": "command",'
echo "           \"command\": \"STARSHIP_HOME=$STARSHIP_HOME CREW_NAME=$XO_NAME python3 $FRAMEWORK_DIR/hooks/session-start.py\""
echo '         }],'
echo '         "Stop": [{'
echo '           "type": "command",'
echo "           \"command\": \"STARSHIP_HOME=$STARSHIP_HOME CREW_NAME=$XO_NAME python3 $FRAMEWORK_DIR/hooks/session-end.py\""
echo '         }],'
echo '         "PreCompact": [{'
echo '           "type": "command",'
echo "           \"command\": \"STARSHIP_HOME=$STARSHIP_HOME CREW_NAME=$XO_NAME python3 $FRAMEWORK_DIR/hooks/pre-compact.py\""
echo '         }],'
echo '         "UserPromptSubmit": [{'
echo '           "type": "command",'
echo "           \"command\": \"STARSHIP_HOME=$STARSHIP_HOME CREW_NAME=$XO_NAME python3 $FRAMEWORK_DIR/hooks/user-prompt-memory.py\""
echo '         }]'
echo '       }'
echo '     }'
echo ""
echo "  4. CREATE YOUR CLAUDE.md:"
echo "     Copy templates/CLAUDE.md.template to your project root"
echo "     Fill in the personality and role details"
echo ""
echo "  5. START WORKING:"
echo "     Open Claude Code in any project directory."
echo "     The hooks will automatically prime context and save session state."
echo ""
echo "Ship's log: $LOG_FILE"
echo "XO berth:   $XO_BERTH"
echo "Config:     $ENV_FILE"
echo ""
