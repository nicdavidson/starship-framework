"""
Telegram Notification Module — Send messages and files to Telegram.

Simple, synchronous Telegram Bot API client using only the requests library.
No external Telegram SDK needed.

Usage:
    from comms.tg_notify import send_message, send_file

    # Send a text message
    send_message("Deployment complete, all systems nominal.")

    # Send with specific parse mode
    send_message("<b>Alert:</b> disk usage at 90%", parse_mode="HTML")

    # Send a file
    send_file("/path/to/report.pdf", caption="Weekly report")

Configuration:
    Set in .env or environment:
    - TELEGRAM_BOT_TOKEN: Bot token from @BotFather
    - TELEGRAM_CHAT_ID: Chat ID to send messages to (get from @userinfobot)
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import requests

STARSHIP_HOME = Path(os.environ.get("STARSHIP_HOME", str(Path.home() / ".starship")))


def _load_config() -> tuple[str, str]:
    """Load TG credentials from environment or .env file."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")

    if not token or not chat_id:
        env_path = STARSHIP_HOME / ".env"
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    k, v = k.strip(), v.strip()
                    if k == "TELEGRAM_BOT_TOKEN" and not token:
                        token = v
                    elif k == "TELEGRAM_CHAT_ID" and not chat_id:
                        chat_id = v

    return token, chat_id


def send_message(
    text: str,
    chat_id: Optional[str] = None,
    parse_mode: Optional[str] = None,
    silent: bool = False,
) -> bool:
    """Send a text message via Telegram.

    Args:
        text: Message text (max 4096 chars per Telegram limit).
        chat_id: Override default chat ID.
        parse_mode: Optional: "HTML", "Markdown", or "MarkdownV2".
        silent: Send without notification sound.

    Returns:
        True if sent successfully, False otherwise.
    """
    token, default_chat_id = _load_config()
    chat_id = chat_id or default_chat_id

    if not token:
        print("[tg] TELEGRAM_BOT_TOKEN not set — cannot send message")
        return False
    if not chat_id:
        print("[tg] TELEGRAM_CHAT_ID not set — cannot send message")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload: dict = {
        "chat_id": chat_id,
        "text": text[:4096],
        "disable_notification": silent,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode

    try:
        r = requests.post(url, json=payload, timeout=10)
        r.raise_for_status()
        return True
    except Exception as e:
        print(f"[tg] Failed to send message: {e}")
        return False


def send_file(
    filepath: str | Path,
    caption: str = "",
    chat_id: Optional[str] = None,
) -> bool:
    """Send a file via Telegram.

    Args:
        filepath: Path to file to send.
        caption: Optional caption (max 1024 chars).
        chat_id: Override default chat ID.

    Returns:
        True if sent successfully, False otherwise.
    """
    token, default_chat_id = _load_config()
    chat_id = chat_id or default_chat_id

    if not token:
        print("[tg] TELEGRAM_BOT_TOKEN not set — cannot send file")
        return False
    if not chat_id:
        print("[tg] TELEGRAM_CHAT_ID not set — cannot send file")
        return False

    path = Path(filepath)
    if not path.is_file():
        print(f"[tg] File not found: {filepath}")
        return False

    url = f"https://api.telegram.org/bot{token}/sendDocument"
    data: dict = {"chat_id": chat_id}
    if caption:
        data["caption"] = caption[:1024]

    try:
        with open(path, "rb") as f:
            r = requests.post(url, data=data, files={"document": (path.name, f)}, timeout=60)
            r.raise_for_status()
        return True
    except Exception as e:
        print(f"[tg] Failed to send file: {e}")
        return False
