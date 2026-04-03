"""Bulk create companies from JSON and trigger /admin/scrape for each.

Behavior:
- Creates companies via admin API from an input JSON file.
- Triggers scrape for each resolved company id.
- Keeps successful companies active.
- Marks companies inactive when scrape fails or produces no accepted jobs.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


def _normalize_name(name: str) -> str:
    lowered = (name or "").strip().lower()
    lowered = lowered.replace("&", " and ")
    lowered = re.sub(r"[^a-z0-9\s]", " ", lowered)
    lowered = re.sub(r"\s+", " ", lowered).strip()
    return lowered


class Runner:
    def __init__(self, base_url: str, admin_key: str, database_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"X-Admin-Key": admin_key, "Content-Type": "application/json"}
        self.engine = create_async_engine(database_url, future=True)

    async def close(self) -> None:
        await self.engine.dispose()

    async def _get_company_id_by_name(self, name: str) -> int | None:
        normalized_name = _normalize_name(name)
        query = text(
            "SELECT id FROM companies WHERE normalized_name = :normalized_name LIMIT 1"
        )
        async with self.engine.connect() as conn:
            result = await conn.execute(query, {"normalized_name": normalized_name})
            row = result.first()
            return int(row[0]) if row else None

    async def _set_company_active(self, company_id: int, is_active: bool) -> None:
        query = text(
            "UPDATE companies SET is_active = :is_active, updated_at = now() WHERE id = :id"
        )
        async with self.engine.begin() as conn:
            await conn.execute(query, {"is_active": is_active, "id": company_id})

    async def _create_or_resolve_company_id(
        self, client: httpx.AsyncClient, payload: dict[str, Any]
    ) -> int | None:
        resp = await client.post(
            f"{self.base_url}/admin/companies",
            headers=self.headers,
            json=payload,
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            return int(data["id"])

        # If creation fails (validation/etc.), resolve by normalized name.
        return await self._get_company_id_by_name(payload["name"])

    async def run_one(
        self, client: httpx.AsyncClient, payload: dict[str, Any]
    ) -> tuple[str, str]:
        name = str(payload.get("name") or "").strip()
        if not name:
            return "failed", "missing_name"

        resolved_id = await self._create_or_resolve_company_id(client, payload)
        if resolved_id is None:
            return "failed", f"{name}: create_or_resolve_failed"

        scrape_resp = await client.post(
            f"{self.base_url}/admin/scrape/{resolved_id}",
            headers=self.headers,
        )
        if scrape_resp.status_code != 200:
            await self._set_company_active(resolved_id, False)
            return "inactive", f"{name}: scrape_http_{scrape_resp.status_code}"

        result = scrape_resp.json()
        quality = result.get("quality") or {}
        accepted_count = int(quality.get("accepted_count") or 0)
        scrape_meta = result.get("scrape_meta") or {}
        raw_jobs = int(scrape_meta.get("jobs_count") or 0)

        if accepted_count <= 0 or raw_jobs <= 0:
            await self._set_company_active(resolved_id, False)
            return "inactive", f"{name}: accepted={accepted_count} raw_jobs={raw_jobs}"

        await self._set_company_active(resolved_id, True)
        return "active", f"{name}: accepted={accepted_count} raw_jobs={raw_jobs}"


async def _async_main(args: argparse.Namespace) -> int:
    load_dotenv()
    admin_key = os.getenv("ADMIN_API_KEY", "").strip()
    db_url = os.getenv("DATABASE_URL", "").strip()
    if not admin_key:
        raise RuntimeError("ADMIN_API_KEY missing in environment")
    if not db_url:
        raise RuntimeError("DATABASE_URL missing in environment")

    json_path = Path(args.input_json)
    companies = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(companies, list):
        raise RuntimeError("Input JSON must be an array of company objects")

    runner = Runner(args.base_url, admin_key, db_url)
    counts = {"active": 0, "inactive": 0, "failed": 0}
    try:
        timeout = httpx.Timeout(args.timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            for row in companies:
                if not isinstance(row, dict):
                    counts["failed"] += 1
                    print("failed: non-object row in json")
                    continue
                payload = dict(row)
                payload["is_active"] = True
                status, message = await runner.run_one(client, payload)
                counts[status] += 1
                print(f"{status}: {message}")
    finally:
        await runner.close()

    print(
        f"\nDone. active={counts['active']} inactive={counts['inactive']} failed={counts['failed']}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create companies from JSON and trigger /admin/scrape."
    )
    parser.add_argument(
        "--input-json",
        default="greenhouse_companies.json",
        help="Path to company list JSON",
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="API base URL",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=900.0,
        help=(
            "Per-request timeout in seconds (scrapes with many jobs can exceed a few minutes). "
            "Override if needed, e.g. 1800 for very large boards."
        ),
    )
    args = parser.parse_args()
    return asyncio.run(_async_main(args))


if __name__ == "__main__":
    raise SystemExit(main())

