#!/usr/bin/env python3
"""
Telegram MCP Server — Expose Telegram messaging as MCP tools.

Any Claude Code agent with this MCP server configured can send messages,
photos, and files to Telegram without importing anything directly.

Usage:
    # Add to Claude Code MCP config (~/.claude/settings.json or project .mcp.json):
    {
        "mcpServers": {
            "telegram": {
                "command": "python3",
                "args": ["/path/to/starship-framework/comms/tg_mcp_server.py"],
                "env": {
                    "TELEGRAM_BOT_TOKEN": "your-bot-token",
                    "TELEGRAM_CHAT_ID": "your-chat-id"
                }
            }
        }
    }

    # Then any crew member can use:
    #   tg_send_message(text="Hello Captain!")
    #   tg_send_photo(file_path="/path/to/image.png", caption="Check this out")
    #   tg_send_file(file_path="/path/to/report.pdf")

Configuration:
    Environment variables:
    - TELEGRAM_BOT_TOKEN: Bot token from @BotFather
    - TELEGRAM_CHAT_ID: Default chat ID for messages
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "starship-tg"
SERVER_VERSION = "0.2.0"

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"


def log(msg: str) -> None:
    print(f"[starship-tg] {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "tg_send_message",
        "description": "Send a text message to Telegram. Use for status updates, alerts, questions to Captain, or task completion reports.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Message text to send (max 4096 chars).",
                },
                "parse_mode": {
                    "type": "string",
                    "description": "Optional parse mode.",
                    "enum": ["Markdown", "MarkdownV2", "HTML"],
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "tg_send_photo",
        "description": "Send a photo/image file to Telegram.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Absolute path to the image file.",
                },
                "caption": {
                    "type": "string",
                    "description": "Optional caption for the photo.",
                },
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "tg_send_file",
        "description": "Send a document/file to Telegram.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Absolute path to the file.",
                },
                "caption": {
                    "type": "string",
                    "description": "Optional caption for the file.",
                },
            },
            "required": ["file_path"],
        },
    },
]


# ---------------------------------------------------------------------------
# Tool handlers
# ---------------------------------------------------------------------------


def _require_config() -> None:
    if not BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN not set")
    if not CHAT_ID:
        raise ValueError("TELEGRAM_CHAT_ID not set")


def _mime_type(path: Path) -> str:
    return {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png", ".gif": "image/gif",
        ".webp": "image/webp", ".pdf": "application/pdf",
        ".txt": "text/plain", ".csv": "text/csv",
        ".json": "application/json",
    }.get(path.suffix.lower(), "application/octet-stream")


def handle_tool_call(tool_name: str, arguments: dict) -> str:
    _require_config()

    if tool_name == "tg_send_message":
        return _send_message(arguments)
    elif tool_name == "tg_send_photo":
        return _send_photo(arguments)
    elif tool_name == "tg_send_file":
        return _send_file(arguments)
    else:
        raise ValueError(f"Unknown tool: {tool_name}")


def _send_message(args: dict) -> str:
    text = args.get("text", "")
    if not text:
        return "Error: text is required"

    data: dict = {"chat_id": CHAT_ID, "text": text[:4096]}
    parse_mode = args.get("parse_mode")
    if parse_mode:
        data["parse_mode"] = parse_mode

    r = requests.post(f"{TG_API}/sendMessage", json=data, timeout=10)
    r.raise_for_status()

    log(f"sent message ({len(text)} chars)")
    return f"Message sent ({len(text)} chars)"


def _send_photo(args: dict) -> str:
    file_path = args.get("file_path", "")
    if not file_path:
        return "Error: file_path is required"

    path = Path(file_path)
    if not path.is_file():
        return f"Error: file not found: {file_path}"

    caption = args.get("caption", "")
    with open(path, "rb") as f:
        files = {"photo": (path.name, f, _mime_type(path))}
        data: dict = {"chat_id": CHAT_ID}
        if caption:
            data["caption"] = caption[:1024]
        r = requests.post(f"{TG_API}/sendPhoto", data=data, files=files, timeout=60)
        r.raise_for_status()

    log(f"sent photo: {path.name} ({path.stat().st_size} bytes)")
    return f"Photo sent: {path.name}"


def _send_file(args: dict) -> str:
    file_path = args.get("file_path", "")
    if not file_path:
        return "Error: file_path is required"

    path = Path(file_path)
    if not path.is_file():
        return f"Error: file not found: {file_path}"

    caption = args.get("caption", "")
    with open(path, "rb") as f:
        files = {"document": (path.name, f, _mime_type(path))}
        data: dict = {"chat_id": CHAT_ID}
        if caption:
            data["caption"] = caption[:1024]
        r = requests.post(f"{TG_API}/sendDocument", data=data, files=files, timeout=60)
        r.raise_for_status()

    log(f"sent file: {path.name} ({path.stat().st_size} bytes)")
    return f"File sent: {path.name}"


# ---------------------------------------------------------------------------
# JSON-RPC / MCP protocol
# ---------------------------------------------------------------------------


def _jsonrpc_response(rid, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _jsonrpc_error(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def handle_request(request: dict) -> dict | None:
    rid = request.get("id")
    method = request.get("method", "")
    params = request.get("params", {})

    if method == "initialize":
        return _jsonrpc_response(rid, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })

    if method in ("notifications/initialized", "notifications/cancelled"):
        return None

    if method == "tools/list":
        return _jsonrpc_response(rid, {"tools": TOOLS})

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})
        log(f"tool call: {tool_name}")
        try:
            text = handle_tool_call(tool_name, arguments)
            return _jsonrpc_response(rid, {
                "content": [{"type": "text", "text": text}],
            })
        except requests.HTTPError as exc:
            body = exc.response.text if exc.response else str(exc)
            log(f"TG API error: {body}")
            return _jsonrpc_response(rid, {
                "content": [{"type": "text", "text": f"Telegram API error: {body}"}],
                "isError": True,
            })
        except Exception as exc:
            log(f"Error: {exc}\n{traceback.format_exc()}")
            return _jsonrpc_response(rid, {
                "content": [{"type": "text", "text": f"Error: {exc}"}],
                "isError": True,
            })

    if method == "ping":
        return _jsonrpc_response(rid, {})

    return _jsonrpc_error(rid, -32601, f"Method not found: {method}")


# ---------------------------------------------------------------------------
# Main loop (stdio transport)
# ---------------------------------------------------------------------------


def main() -> None:
    log(f"Starting (token={'set' if BOT_TOKEN else 'MISSING'}, chat_id={'set' if CHAT_ID else 'MISSING'})")

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            err = _jsonrpc_error(None, -32700, f"Parse error: {exc}")
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        try:
            response = handle_request(request)
        except Exception as exc:
            log(f"Unhandled error: {exc}\n{traceback.format_exc()}")
            response = _jsonrpc_error(request.get("id"), -32603, f"Internal error: {exc}")

        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()

    log("stdin closed, shutting down.")


if __name__ == "__main__":
    main()
