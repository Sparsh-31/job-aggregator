"""Normalize raw scraped job dicts before persistence."""

import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup

# Common tech keywords for lightweight skill extraction (MVP heuristic).
_SKILL_KEYWORDS = frozenset(
    {
        "python",
        "java",
        "javascript",
        "typescript",
        "react",
        "node",
        "nodejs",
        "sql",
        "postgresql",
        "postgres",
        "mysql",
        "mongodb",
        "redis",
        "aws",
        "azure",
        "gcp",
        "kubernetes",
        "docker",
        "fastapi",
        "django",
        "flask",
        "graphql",
        "rest",
        "api",
        "git",
        "linux",
        "agile",
        "scrum",
        "ci/cd",
        "terraform",
        "kafka",
        "spark",
        "pandas",
        "numpy",
        "machine learning",
        "ml",
        "ai",
        "nlp",
        "go",
        "golang",
        "rust",
        "c++",
        "c#",
        ".net",
        "ruby",
        "rails",
        "php",
        "laravel",
        "swift",
        "kotlin",
        "android",
        "ios",
        "ansible",
    }
)


def _clean_html(html_or_text: str) -> str:
    if not html_or_text:
        return ""
    soup = BeautifulSoup(html_or_text, "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(separator=" ")).strip()


def _normalize_location(value: str | None) -> str | None:
    if not value:
        return None
    return re.sub(r"\s+", " ", value).strip() or None


def _map_job_type(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower()
    mapping = {
        "full-time": "full_time",
        "full time": "full_time",
        "part-time": "part_time",
        "part time": "part_time",
        "contract": "contract",
        "intern": "internship",
        "internship": "internship",
        "remote": "remote",
        "hybrid": "hybrid",
        "onsite": "onsite",
        "on-site": "onsite",
    }
    return mapping.get(v, v[:64])


def _extract_min_experience(text: str) -> int | None:
    m = re.search(
        r"(?:minimum|min\.?|at least)\s*(\d+)\s*(?:\+)?\s*years?",
        text,
        re.IGNORECASE,
    )
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*\+\s*years", text, re.IGNORECASE)
    if m:
        return int(m.group(1))
    return None


def _extract_max_experience(text: str) -> int | None:
    m = re.search(
        r"(?:maximum|max\.?|up to)\s*(\d+)\s*years?",
        text,
        re.IGNORECASE,
    )
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*-\s*(\d+)\s*years", text, re.IGNORECASE)
    if m:
        return int(m.group(2))
    return None


def _extract_skills(text: str) -> list[str]:
    lower = text.lower()
    found: set[str] = set()
    for kw in _SKILL_KEYWORDS:
        if kw in lower:
            found.add(kw.lower())
    return sorted(found)


class JobNormalizer:
    """
    Produces canonical job fields: cleaned description, skills, experience, location, job_type.
    """

    def normalize(self, job: dict) -> dict:
        """
        Accept a raw scraper dict and return fields ready for hashing and repository upsert.

        Expected keys on input: title, description (optional), location, type/job_type,
        apply_url, source_url, posted_date (optional).
        """

        raw_desc = job.get("description") or job.get("raw_description") or ""
        if isinstance(raw_desc, str):
            clean_desc = _clean_html(raw_desc)
        else:
            clean_desc = ""

        title = (job.get("title") or "").strip()
        location = _normalize_location(job.get("location"))

        job_type = job.get("job_type") or job.get("type")
        mapped_type = _map_job_type(job_type if isinstance(job_type, str) else None)

        min_x = job.get("min_experience")
        max_x = job.get("max_experience")
        if min_x is None:
            min_x = _extract_min_experience(clean_desc)
        if max_x is None:
            max_x = _extract_max_experience(clean_desc)

        skills = job.get("skills")
        if not skills:
            skills = _extract_skills(clean_desc)
        else:
            skills = [str(s).strip().lower() for s in skills if s]

        apply_url = job.get("apply_url")
        if isinstance(apply_url, str):
            apply_url = apply_url.strip() or None
        else:
            apply_url = None

        return {
            "title": title,
            "description": clean_desc,
            "raw_description": raw_desc if isinstance(raw_desc, str) else str(raw_desc),
            "location": location,
            "job_type": mapped_type,
            "experience_level": job.get("experience_level"),
            "min_experience": min_x,
            "max_experience": max_x,
            "skills": skills or None,
            "apply_url": apply_url,
            "source_url": job.get("source_url"),
            "posted_date": job.get("posted_date"),
            "scraped_date": datetime.now(timezone.utc),
        }
