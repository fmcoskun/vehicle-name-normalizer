"""Helpers shared by the reference data scripts."""

import json
import time
from datetime import date
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_DIR = ROOT / "data" / "reference"
CACHE_DIR = ROOT / "cache"

MAX_ATTEMPTS = 5
RETRY_STATUS = {429, 500, 502, 503, 504}


def load_yaml(name: str) -> dict:
    """Load a YAML file from the reference folder."""
    return yaml.safe_load((REFERENCE_DIR / name).read_text(encoding="utf-8"))


def load_makes() -> list[str]:
    """Return all configured makes, tier 1 first."""
    config = load_yaml("makes_config.yaml")
    return config["tier1"] + config["tier2"]


def fetch_json(
    url: str, params: dict[str, str], cache_file: Path, pause: float, refresh: bool = False
) -> list[dict] | dict:
    """GET a JSON document, using the cached copy if there is one.

    Sleeps after each request. Retries with backoff, or after the time the server asks for.
    """
    if cache_file.exists() and not refresh:
        return json.loads(cache_file.read_text(encoding="utf-8"))["data"]
    headers = {"User-Agent": "vnorm-reference-builder/0.1", "Accept": "application/json"}
    for attempt in range(1, MAX_ATTEMPTS + 1):
        wait = 5.0 * 2 ** (attempt - 1)
        try:
            response = requests.get(url, params=params, headers=headers, timeout=60)
            if response.status_code not in RETRY_STATUS:
                response.raise_for_status()
                data = response.json()
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                content = {"accessed": date.today().isoformat(), "data": data}
                cache_file.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
                time.sleep(pause)
                return data
            problem = f"HTTP {response.status_code}"
            retry_after = response.headers.get("Retry-After", "")
            wait = max(wait, float(retry_after)) if retry_after.isdecimal() else wait
        except (requests.ConnectionError, requests.Timeout) as error:
            problem = type(error).__name__
        if attempt < MAX_ATTEMPTS:
            print(f"  {problem}, retrying in {wait:.0f} s", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"giving up on {cache_file.name} after {MAX_ATTEMPTS} attempts: {problem}")
