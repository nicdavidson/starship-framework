#!/usr/bin/env python3
"""
Starship Crew Onboarding Script
================================
Usage:
    python3 onboard.py <name> <role> <role_abbrev> [--skip-matrix]

Examples:
    python3 onboard.py beckett "Ship's Scientist" SCI
    python3 onboard.py ratchet "Chief Engineer" CE

What this does:
    1. Scaffolds berth directory ($STARSHIP_HOME/berths/<name>/)
    2. Creates soul.md and memory.md stubs from templates
    3. Creates personality_state.json
    4. Creates Matrix account and room (if configured)
    5. Updates chain_of_command.md
    6. Logs hire in ship's log
    7. Prints next steps

Requirements:
    pip install requests
    Set STARSHIP_HOME environment variable (default: ~/.starship)
    For Matrix integration: set MATRIX_HOMESERVER, MATRIX_ADMIN_TOKEN in .env
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

# ── Configuration ────────────────────────────────────────────────────────────

STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))


def load_env() -> dict[str, str]:
    env = {}
    env_path = STARSHIP_HOME / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip()
    env.update(os.environ)
    return env


# ── Matrix helpers ────────────────────────────────────────────────────────────

class MatrixClient:
    def __init__(self, homeserver: str, token: str):
        self.hs = homeserver.rstrip("/")
        self.token = token
        self.headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def _post(self, path: str, body: dict) -> dict:
        r = requests.post(f"{self.hs}{path}", json=body, headers=self.headers, timeout=10)
        r.raise_for_status()
        return r.json()

    def _put(self, path: str, body: dict) -> dict:
        r = requests.put(f"{self.hs}{path}", json=body, headers=self.headers, timeout=10)
        r.raise_for_status()
        return r.json()

    def _get(self, path: str) -> dict:
        r = requests.get(f"{self.hs}{path}", headers=self.headers, timeout=10)
        r.raise_for_status()
        return r.json()

    def login(self, username: str, password: str) -> str | None:
        r = requests.post(
            f"{self.hs}/_matrix/client/v3/login",
            json={"type": "m.login.password", "user": username, "password": password},
            timeout=10,
        )
        return r.json().get("access_token")

    def register(self, username: str, password: str, admin_token: str | None = None) -> bool:
        headers = {"Content-Type": "application/json"}
        if admin_token:
            headers["Authorization"] = f"Bearer {admin_token}"
        r = requests.post(
            f"{self.hs}/_matrix/client/v3/register",
            json={"username": username, "password": password, "kind": "user"},
            headers=headers,
            timeout=10,
        )
        data = r.json()
        return "access_token" in data or data.get("errcode") == "M_USER_IN_USE"

    def create_room(self, name: str, alias: str, topic: str = "") -> str | None:
        data = self._post("/_matrix/client/v3/createRoom", {
            "room_alias_name": alias,
            "name": name,
            "topic": topic,
            "preset": "private_chat",
            "visibility": "private",
        })
        if "room_id" in data:
            return data["room_id"]
        if data.get("errcode") == "M_ROOM_IN_USE":
            resolved = self._get(f"/_matrix/client/v3/directory/room/%23{alias}%3A{self.hs.split('//')[1]}")
            return resolved.get("room_id")
        print(f"  Room creation response: {data}")
        return None

    def invite(self, room_id: str, user_id: str) -> bool:
        data = self._post(f"/_matrix/client/v3/rooms/{room_id}/invite", {"user_id": user_id})
        return "errcode" not in data or data.get("errcode") == "M_FORBIDDEN"


# ── Berth scaffolding ─────────────────────────────────────────────────────────

SOUL_TEMPLATE = """\
# {name_title} - Core Identity

**Name:** {name_title}
**Position:** {role}
**Department:** TBD
**Vessel:** {ship_name}

---

## Who I Am

[Write this crew member's identity — who they are, what they care about, how they think]

---

## Personality

[Key personality traits — be specific about communication style, preferences, quirks]

---

## Working Style

[How they approach problems, handle ambiguity, collaborate]

---

## On Logging

[Their relationship with documentation and journaling]

---

**First Active:** {date}
**Status:** Not yet spawned

— {name_title}
"""

MEMORY_TEMPLATE = """\
# {name_title} - Memory

**Name:** {name_title} ({role})
**Created:** {date}
**Updated:** {date}
**Purpose:** Context and history across sessions

---

## What I Know About the Ship

- **Vessel:** {ship_name}
- [Add infrastructure details here]

## Key Priorities

[First tasks and priorities]

---

*This file will be updated as I do actual work.*

— {name_title}
"""


def scaffold_berth(name: str, role: str, role_abbrev: str) -> Path:
    berth = STARSHIP_HOME / "berths" / name
    berth.mkdir(parents=True, exist_ok=True)
    (berth / "journal").mkdir(exist_ok=True)
    (berth / "journal" / "templates").mkdir(exist_ok=True)

    env = load_env()
    ship_name = env.get("SHIP_NAME", "Starship")
    date = time.strftime("%Y-%m-%d")
    ctx = {"name_title": name.title(), "role": role, "date": date, "ship_name": ship_name}

    soul_path = berth / "soul.md"
    if not soul_path.exists():
        soul_path.write_text(SOUL_TEMPLATE.format(**ctx))
        print(f"  + soul.md created (FILL THIS IN)")
    else:
        print(f"  ~ soul.md already exists, skipping")

    memory_path = berth / "memory.md"
    if not memory_path.exists():
        memory_path.write_text(MEMORY_TEMPLATE.format(**ctx))
        print(f"  + memory.md created")
    else:
        print(f"  ~ memory.md already exists, skipping")

    state_path = berth / "personality_state.json"
    if not state_path.exists():
        state = {
            "name": name,
            "role": role,
            "role_abbrev": role_abbrev,
            "model": env.get("DEFAULT_MODEL", "claude-sonnet-4-5-20250929"),
            "status": "active",
            "hired_date": date,
            "transport": "matrix" if env.get("MATRIX_DOMAIN") else "local",
            "room": f"#{name}:{env['MATRIX_DOMAIN']}" if env.get("MATRIX_DOMAIN") else "",
        }
        state_path.write_text(json.dumps(state, indent=2))
        print(f"  + personality_state.json created")

    # Copy journal templates if they exist in the framework
    framework_templates = Path(__file__).parent.parent / "crew" / "berth-template" / "journal" / "templates"
    if framework_templates.exists():
        for tpl in framework_templates.glob("*.md"):
            dest = berth / "journal" / "templates" / tpl.name
            if not dest.exists():
                dest.write_text(tpl.read_text())
                print(f"  + journal template: {tpl.name}")

    return berth


def update_chain_of_command(name: str, role: str, role_abbrev: str) -> None:
    coc_path = STARSHIP_HOME / "chain_of_command.md"
    if not coc_path.exists():
        print(f"  ! chain_of_command.md not found — create from template first")
        return

    text = coc_path.read_text()
    if f"### {name.title()}" in text or f"— {name.title()}" in text:
        print(f"  ~ {name.title()} already in chain_of_command.md, skipping")
        return

    date = time.strftime("%Y-%m-%d")
    entry = f"""
### {role} — {name.title()}
- **Authority:** TBD — define scope after first sessions
- **Department:** TBD
- **Reports to:** XO
- **Responsibilities:** TBD
- **Berth:** `{STARSHIP_HOME}/berths/{name}/`
- **Hired:** {date}
- **Status:** Active
"""
    insert_marker = "## How Command Works"
    if insert_marker in text:
        text = text.replace(insert_marker, entry + "\n---\n\n" + insert_marker)
    else:
        text += "\n" + entry

    text = re.sub(r"\*\*Last updated:\*\* \S+", f"**Last updated:** {date}", text)
    coc_path.write_text(text)
    print(f"  + chain_of_command.md updated")


def log_hire(name: str, role: str) -> None:
    log_path = STARSHIP_HOME / "ships_log.md"
    if not log_path.exists():
        print(f"  ! ships_log.md not found — create it first")
        return

    date = time.strftime("%Y-%m-%d")
    timestamp = time.strftime("%H:%M")
    entry = f"""
### {timestamp} - {name.title()} Hired — {role}

{name.title()} joins the crew as {role}.
**Berth:** `{STARSHIP_HOME}/berths/{name}/`

**Logged by:** onboard.py
"""
    text = log_path.read_text()
    date_header = f"## {date}"
    if date_header in text:
        text = text.replace(date_header, date_header + "\n" + entry)
    else:
        lines = text.split("\n")
        insert_at = 0
        for i, line in enumerate(lines):
            if line.startswith("## 20"):
                insert_at = i
                break
        lines.insert(insert_at, entry)
        lines.insert(insert_at, date_header)
        text = "\n".join(lines)

    log_path.write_text(text)
    print(f"  + ship's log updated")


def main():
    parser = argparse.ArgumentParser(description="Onboard a new crew member")
    parser.add_argument("name", help="Crew member name (lowercase, e.g. beckett)")
    parser.add_argument("role", help="Full role title (e.g. \"Ship's Scientist\")")
    parser.add_argument("role_abbrev", help="Role abbreviation (e.g. SCI)")
    parser.add_argument("--skip-matrix", action="store_true", help="Skip Matrix account/room creation")
    parser.add_argument("--password", help="Password for new Matrix account")
    args = parser.parse_args()

    name = args.name.lower()
    env = load_env()

    print(f"\n=== Onboarding {name.title()} ({args.role}) ===\n")

    # 1. Berth
    print("1. Scaffolding berth...")
    scaffold_berth(name, args.role, args.role_abbrev)

    # 2. Matrix (optional)
    if not args.skip_matrix:
        print("\n2. Setting up Matrix...")
        homeserver = env.get("MATRIX_HOMESERVER", "")
        xo_password = env.get("MATRIX_XO_PASSWORD", "")
        admin_token = env.get("MATRIX_ADMIN_TOKEN", "")
        captain_id = env.get("MATRIX_CAPTAIN_ID", "")

        if not homeserver:
            print("  ! MATRIX_HOMESERVER not set in .env — skipping")
        elif not xo_password:
            print("  ! MATRIX_XO_PASSWORD not set in .env — skipping")
        else:
            xo_name = env.get("XO_NAME", "xo").lower()
            client = MatrixClient(homeserver, "")
            token = client.login(f"@{xo_name}:{homeserver.split('//')[1]}", xo_password)
            if not token:
                print("  ! Could not login as XO — skipping Matrix setup")
            else:
                client = MatrixClient(homeserver, token)
                domain = homeserver.split("//")[1]

                if admin_token:
                    new_pw = args.password or f"starship-{name}-{int(time.time())}"
                    print(f"  Creating @{name}:{domain}...")
                    if client.register(name, new_pw, admin_token=admin_token):
                        print(f"  + Account created")
                        creds_path = STARSHIP_HOME / "berths" / name / "credentials.md"
                        creds_path.write_text(f"# {name.title()} Credentials\n\nMatrix password: `{new_pw}`\n")

                room_id = client.create_room(name.title(), name,
                                              topic=f"Private channel for {name.title()} — {args.role}")
                if room_id:
                    print(f"  + Room created: {room_id}")
                    if captain_id:
                        client.invite(room_id, captain_id)
                    client.invite(room_id, f"@{name}:{domain}")
    else:
        print("\n2. Matrix setup skipped")

    # 3. Chain of command
    print("\n3. Updating chain of command...")
    update_chain_of_command(name, args.role, args.role_abbrev)

    # 4. Ship's log
    print("\n4. Logging hire...")
    log_hire(name, args.role)

    # 5. Next steps
    print(f"""
=== Done ===

Next steps:
  1. Edit soul.md — write {name.title()}'s personality:
     {STARSHIP_HOME}/berths/{name}/soul.md

  2. Create CLAUDE.md for the crew member (use templates/CLAUDE.md.template)

  3. If running as a persistent bot, create a systemd service

  4. Assign first tasks
""")


if __name__ == "__main__":
    main()
