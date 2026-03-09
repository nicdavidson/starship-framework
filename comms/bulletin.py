"""
Bulletin Board — Async crew communication channel.

Not real-time chat. A dead drop. Post updates, read what others have been doing.
Think of it as a ship-wide whiteboard that persists.

Usage:
    from comms.bulletin import Bulletin
    board = Bulletin()

    # Post an update
    board.post("ratchet", "Finished RAID migration, all clear", tags=["ops", "storage"])

    # Read recent posts
    print(board.summary())

    # Read posts from a specific crew member
    for entry in board.from_author("atlas"):
        print(entry['msg'])

    # Read posts with a specific tag
    for entry in board.with_tag("ops"):
        print(f"{entry['author']}: {entry['msg']}")
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional


STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))
BULLETIN_FILE = STARSHIP_HOME / "comms" / "bulletin.jsonl"


class Bulletin:
    def __init__(self, path: Optional[Path] = None):
        self.path = path or BULLETIN_FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def post(self, author: str, msg: str, tags: Optional[list[str]] = None) -> dict:
        """Post a message to the bulletin board."""
        entry = {
            "ts": datetime.now().isoformat(),
            "author": author,
            "msg": msg,
            "tags": tags or [],
        }
        with open(self.path, "a") as f:
            f.write(json.dumps(entry) + "\n")
        return entry

    def read(self, limit: int = 50) -> list[dict]:
        """Read the most recent bulletin entries."""
        if not self.path.exists():
            return []
        entries = []
        for line in self.path.read_text().strip().split("\n"):
            if line:
                entries.append(json.loads(line))
        return entries[-limit:]

    def from_author(self, author: str, limit: int = 20) -> list[dict]:
        """Read posts from a specific crew member."""
        return [e for e in self.read(200) if e.get("author") == author][-limit:]

    def with_tag(self, tag: str, limit: int = 20) -> list[dict]:
        """Read posts with a specific tag."""
        return [e for e in self.read(200) if tag in e.get("tags", [])][-limit:]

    def summary(self, limit: int = 10) -> str:
        """Human-readable summary of recent posts."""
        entries = self.read(limit)
        if not entries:
            return "Bulletin board is empty."
        lines = [f"=== Bulletin Board ({len(entries)} recent) ==="]
        for e in entries:
            ts = e["ts"][:16].replace("T", " ")
            tags = f" [{', '.join(e.get('tags', []))}]" if e.get("tags") else ""
            lines.append(f"  [{ts}] {e['author']}: {e['msg']}{tags}")
        return "\n".join(lines)
