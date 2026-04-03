"""Parsers turn raw HTTP or browser payloads into structured job dicts."""

from app.parsers.html_job_parser import HTMLJobListParser

__all__ = ["HTMLJobListParser"]
