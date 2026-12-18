"""Read seed URLs and prepare initial candidates for the scheduler."""

import json
from pathlib import Path

from crawlme.pioneer.models import Candidate
from crawlme.urls import URL


def read_seeds(value: str | None) -> tuple[list[str], list[str] | None]:
    """Read comma-separated URLs or a JSON seed file with optional domain limits."""
    text = (value or "").strip()
    if not text or text.lower().startswith(("http://", "https://")):
        return [part.strip() for part in text.split(",") if part.strip()], None

    try:
        data = json.loads(Path(text).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read seed file {text}: {exc}") from exc

    urls = data.get("seeds") if isinstance(data, dict) else data
    domains = data.get("allowed_domains") if isinstance(data, dict) else None
    seeds = [url for url in urls if isinstance(url, str) and url.strip()] if isinstance(urls, list) else []
    return seeds, domains if isinstance(domains, list) else None


def make_candidates(seeds: list[str]) -> list[Candidate]:
    """Keep original URLs until the scheduler canonicalizes them."""
    return [Candidate(url=URL(raw=url, canonical=url, url_key=url)) for url in seeds if url.strip()]
