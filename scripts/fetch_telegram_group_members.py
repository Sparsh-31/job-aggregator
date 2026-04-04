"""Export Telegram group / supergroup members to JSON using a user account (Telethon).

Bots cannot list chat members. Use api_id + api_hash from https://my.telegram.org/apps
and sign in once interactively; a session file is created for later runs.

Usage (from repo root, after activating venv):

  pip install telethon
  python scripts/fetch_telegram_group_members.py --output data/telegram_members.json

Env (optional if you pass --group):

  TELEGRAM_API_ID
  TELEGRAM_API_HASH
  TELEGRAM_GROUP_USERNAME   e.g. mygroup or https://t.me/mygroup
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import FloodWaitError

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_config() -> tuple[int, str, str | None]:
    load_dotenv(REPO_ROOT / ".env")
    raw_id = os.getenv("TELEGRAM_API_ID", "").strip()
    api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()
    group_default = os.getenv("TELEGRAM_GROUP_USERNAME", "").strip() or None
    if not raw_id or not api_hash:
        print(
            "Missing TELEGRAM_API_ID or TELEGRAM_API_HASH in environment or .env.\n"
            "Create them at https://my.telegram.org/apps (user API, not BotFather).",
            file=sys.stderr,
        )
        sys.exit(1)
    try:
        api_id = int(raw_id)
    except ValueError:
        print("TELEGRAM_API_ID must be an integer.", file=sys.stderr)
        sys.exit(1)
    return api_id, api_hash, group_default


def _user_to_dict(user: object) -> dict:
    """Serialize a Telethon User to a plain dict (JSON-safe)."""
    return {
        "id": user.id,
        "is_bot": bool(getattr(user, "bot", False)),
        "first_name": user.first_name,
        "last_name": user.last_name,
        "username": user.username,
        "is_premium": bool(getattr(user, "premium", False)),
    }


async def _run(
    api_id: int,
    api_hash: str,
    session_name: str,
    group: str,
    output: Path,
    delay_seconds: float,
) -> None:
    session_path = REPO_ROOT / session_name
    async with TelegramClient(str(session_path), api_id, api_hash) as client:
        entity = await client.get_entity(group)
        members: list[dict] = []
        count = 0
        async for user in client.iter_participants(entity):
            members.append(_user_to_dict(user))
            count += 1
            if count % 200 == 0:
                print(f"Fetched {count}…", flush=True)
            if delay_seconds > 0 and count % 100 == 0:
                await asyncio.sleep(delay_seconds)

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as f:
        json.dump(members, f, ensure_ascii=False, indent=2)
    print(f"Wrote {len(members)} users to {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Telegram group members to JSON.")
    parser.add_argument(
        "--group",
        help="Group @username, numeric id, or t.me link (overrides TELEGRAM_GROUP_USERNAME)",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=REPO_ROOT / "data" / "telegram_members.json",
        help="Output JSON path (default: data/telegram_members.json)",
    )
    parser.add_argument(
        "--session",
        default="telethon_user",
        help="Session file base name in repo root (default: telethon_user → telethon_user.session)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Seconds to sleep every 100 members (0 = none; try 1 for very large groups)",
    )
    args = parser.parse_args()

    api_id, api_hash, group_env = _load_config()
    group = (args.group or group_env or "").strip()
    if not group:
        print(
            "No group specified. Set TELEGRAM_GROUP_USERNAME in .env or pass --group.",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        asyncio.run(_run(api_id, api_hash, args.session, group, args.output, args.delay))
    except FloodWaitError as e:
        print(f"Telegram asked to wait {e.seconds}s. Re-run after waiting.", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
