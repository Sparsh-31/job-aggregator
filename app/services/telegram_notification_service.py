"""Telegram notification service for latest job alerts."""

from __future__ import annotations

import html
import logging

import httpx
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.models.company import Company
from app.models.job import Job

logger = logging.getLogger(__name__)


class TelegramNotificationService:
    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings or get_settings()

    async def send_latest_jobs_alert(self) -> dict:
        token = (self._settings.telegram_bot_token or "").strip()
        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN is missing")

        raw_chat_ids = (self._settings.telegram_chat_ids or "").strip()
        if not raw_chat_ids:
            raise ValueError("TELEGRAM_CHAT_IDS is missing")
        chat_ids = [cid.strip() for cid in raw_chat_ids.split(",") if cid.strip()]
        if not chat_ids:
            raise ValueError("TELEGRAM_CHAT_IDS has no valid chat id")

        target_count = int(self._settings.telegram_jobs_per_message)
        candidates = await self._fetch_latest_jobs(limit=max(50, target_count * 10))
        selected = self._select_diverse_jobs(candidates, target_count=target_count)
        message = self._build_message(selected)

        sent = 0
        failed = 0
        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        send_url = f"https://api.telegram.org/bot{token}/sendMessage"
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            for chat_id in chat_ids:
                payload = {
                    "chat_id": chat_id,
                    "text": message,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                }
                try:
                    resp = await client.post(send_url, json=payload)
                    resp.raise_for_status()
                    sent += 1
                except Exception as exc:  # noqa: BLE001
                    failed += 1
                    logger.warning("Telegram send failed chat_id=%s: %s", chat_id, exc)

        logger.info(
            "Telegram alert sent chats_ok=%s chats_failed=%s selected_jobs=%s",
            sent,
            failed,
            len(selected),
        )
        return {
            "selected_jobs": len(selected),
            "chat_targets": len(chat_ids),
            "sent": sent,
            "failed": failed,
            "job_ids": [j["id"] for j in selected],
        }

    async def _fetch_latest_jobs(self, *, limit: int) -> list[dict]:
        stmt = (
            select(Job, Company)
            .join(Company, Job.company_id == Company.id)
            .where(Job.is_active.is_(True))
            .order_by(desc(Job.created_at))
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        rows = result.all()
        out: list[dict] = []
        for job, company in rows:
            out.append(
                {
                    "id": job.id,
                    "title": job.title,
                    "location": job.location,
                    "apply_url": job.apply_url,
                    "company_id": company.id,
                    "company_name": company.name,
                    "created_at": job.created_at,
                }
            )
        return out

    def _select_diverse_jobs(self, rows: list[dict], *, target_count: int) -> list[dict]:
        selected: list[dict] = []
        selected_ids: set[int] = set()
        seen_companies: set[int] = set()

        for row in rows:
            if len(selected) >= target_count:
                break
            company_id = int(row["company_id"])
            job_id = int(row["id"])
            if company_id in seen_companies or job_id in selected_ids:
                continue
            if not row.get("apply_url"):
                continue
            selected.append(row)
            selected_ids.add(job_id)
            seen_companies.add(company_id)

        if len(selected) < target_count:
            for row in rows:
                if len(selected) >= target_count:
                    break
                job_id = int(row["id"])
                if job_id in selected_ids:
                    continue
                if not row.get("apply_url"):
                    continue
                selected.append(row)
                selected_ids.add(job_id)
        return selected

    def _build_message(self, jobs: list[dict]) -> str:
        if not jobs:
            return "No new jobs available right now."
        lines = ["<b>Latest Jobs</b>", ""]
        for idx, row in enumerate(jobs, start=1):
            title = html.escape(str(row.get("title") or "Untitled"))
            company = html.escape(str(row.get("company_name") or "Unknown Company"))
            location = html.escape(str(row.get("location") or "Location not specified"))
            apply_url = html.escape(str(row.get("apply_url") or ""))
            lines.append(f"{idx}. <b>{title}</b>")
            lines.append(f"   {company} | {location}")
            if apply_url:
                lines.append(f"   <a href=\"{apply_url}\">Apply</a>")
            lines.append("")
        return "\n".join(lines).strip()

