"""
Inbox System — Async crew-to-crew messaging.

Each crew member has an inbox directory with unread/ and read/ subfolders.
Messages are plain text files — simple, git-trackable, and human-readable.

Usage:
    from comms.inbox import check_inbox, mark_read, send_message, create_proposal

    # Check my inbox
    inbox = check_inbox()
    print(f"Unread: {len(inbox['unread'])}")

    for msg in inbox['unread']:
        print(msg['filename'], msg['content'])
        mark_read(msg['path'])

    # Send a message to another crew member
    send_message("ratchet", "Bridge UI question", "What framework should we use?")

    # Create a proposal for Captain
    create_proposal(
        subject="Add GPU monitoring",
        content="## Summary\\nWe should add nvidia-smi polling...",
        proposal_type="New Task"
    )
"""

import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional


STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))
INBOX_ROOT = STARSHIP_HOME / "inbox"
CREW_NAME = os.environ.get("CREW_NAME", "unknown")


def _ensure_inbox(name: str) -> tuple[Path, Path]:
    """Ensure inbox directories exist for a crew member."""
    unread = INBOX_ROOT / name / "unread"
    read = INBOX_ROOT / name / "read"
    unread.mkdir(parents=True, exist_ok=True)
    read.mkdir(parents=True, exist_ok=True)
    return unread, read


def check_inbox(name: str = None) -> dict:
    """Check a crew member's inbox. Defaults to current CREW_NAME."""
    name = name or CREW_NAME
    unread_dir, read_dir = _ensure_inbox(name)

    unread = []
    for f in sorted(unread_dir.iterdir()):
        if f.is_file() and f.suffix == ".md":
            unread.append({
                "filename": f.name,
                "path": f,
                "content": f.read_text(),
            })

    return {
        "unread": unread,
        "unread_count": len(unread),
    }


def mark_read(msg_path: Path) -> None:
    """Move a message from unread/ to read/."""
    read_dir = msg_path.parent.parent / "read"
    read_dir.mkdir(parents=True, exist_ok=True)
    msg_path.rename(read_dir / msg_path.name)


def send_message(to: str, subject: str, content: str, from_name: str = None) -> Path:
    """Send a message to a crew member's inbox."""
    from_name = from_name or CREW_NAME
    unread_dir, _ = _ensure_inbox(to)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = subject.lower().replace(" ", "-")[:40]
    filename = f"{timestamp}_{from_name}_{slug}.md"

    msg_path = unread_dir / filename
    msg_content = f"""# {subject}

**From:** {from_name}
**Date:** {datetime.now().strftime("%Y-%m-%d %H:%M")}

---

{content}
"""
    msg_path.write_text(msg_content)
    return msg_path


def create_proposal(subject: str, content: str, proposal_type: str = "General",
                    to: str = "captain") -> Path:
    """Create a formal proposal — goes to Captain's inbox by default."""
    from_name = CREW_NAME
    unread_dir, _ = _ensure_inbox(to)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = subject.lower().replace(" ", "-")[:40]
    filename = f"{timestamp}_{from_name}_proposal_{slug}.md"

    msg_path = unread_dir / filename
    msg_content = f"""# Proposal: {subject}

**Type:** {proposal_type}
**From:** {from_name}
**Date:** {datetime.now().strftime("%Y-%m-%d %H:%M")}
**Status:** Pending Review

---

{content}

---

*Awaiting Captain's decision.*
"""
    msg_path.write_text(msg_content)
    return msg_path
