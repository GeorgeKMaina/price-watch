"""Send each scraper run to Databricks as one file (in addition to, or instead of, Supabase).

Every run uploads two files into a Unity Catalog volume:
    <dir>/<competitor>/<competitor>_<YYYYmmddTHHMMSSZ>.csv.gz    every product seen in the run
    <dir>/<competitor>/<competitor>_<YYYYmmddTHHMMSSZ>.run.json  run status, counts and any error

A Databricks notebook in the nightly job reads new files and builds the price history, promotions,
offers and pack offers there. The upload uses the Databricks Files API over HTTPS.

Settings (environment variables, GitHub Actions secrets, or the .env file on the office PC):
    DATABRICKS_HOST            e.g. https://dbc-xxxxxxxx-xxxx.cloud.databricks.com
    DATABRICKS_CLIENT_ID       service principal (recommended) ...
    DATABRICKS_CLIENT_SECRET   ... and its OAuth secret
    DATABRICKS_TOKEN           or a personal access token instead of the two above
    DATABRICKS_UPLOAD_DIR      optional, default /Volumes/hu_dw_dev/control/pricewatch_inbox

Never put any of these values in a file that is committed to the repository.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import os
import time
from datetime import datetime, timezone

import requests

DEFAULT_DIR = "/Volumes/hu_dw_dev/control/pricewatch_inbox"

COLUMNS = [
    "competitor", "sku", "name", "url", "currency", "site_category", "target_category", "my_category",
    "product_group", "key_item", "retailer_code", "barcode", "normal_price", "promo_price", "in_stock",
    "observed_at", "offer_label", "offer_from", "offer_to", "offer_unknown",
]


def _load_dotenv() -> None:
    """Read KEY=value lines from the project's .env file (the office PC); existing settings win."""
    from pathlib import Path
    env = Path(__file__).resolve().parent.parent / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def configured() -> bool:
    _load_dotenv()
    host = os.environ.get("DATABRICKS_HOST")
    has_sp = os.environ.get("DATABRICKS_CLIENT_ID") and os.environ.get("DATABRICKS_CLIENT_SECRET")
    return bool(host and (has_sp or os.environ.get("DATABRICKS_TOKEN")))


def _host() -> str:
    h = os.environ["DATABRICKS_HOST"].strip().rstrip("/")
    return h if h.startswith("http") else "https://" + h


_token_cache: dict = {}


def _token() -> str:
    """OAuth token for a service principal (cached until shortly before it expires), else the PAT."""
    cid, secret = os.environ.get("DATABRICKS_CLIENT_ID"), os.environ.get("DATABRICKS_CLIENT_SECRET")
    if cid and secret:
        if _token_cache.get("exp", 0) > time.time() + 60:
            return _token_cache["tok"]
        r = requests.post(f"{_host()}/oidc/v1/token", auth=(cid, secret),
                          data={"grant_type": "client_credentials", "scope": "all-apis"}, timeout=60)
        r.raise_for_status()
        j = r.json()
        _token_cache.update(tok=j["access_token"], exp=time.time() + int(j.get("expires_in", 3600)))
        return _token_cache["tok"]
    return os.environ["DATABRICKS_TOKEN"].strip()


def _put(path: str, data: bytes) -> None:
    """Upload bytes to a volume path, overwriting. Retries a few times on network or server errors."""
    url = f"{_host()}/api/2.0/fs/files{path}"
    last = None
    for attempt in range(1, 5):
        try:
            r = requests.put(url, params={"overwrite": "true"}, data=data, timeout=300,
                             headers={"Authorization": f"Bearer {_token()}", "Content-Type": "application/octet-stream"})
            if r.status_code < 300:
                return
            last = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code in (400, 401, 403, 404):
                break            # a settings or permission problem: retrying won't help
        except requests.RequestException as e:
            last = f"{type(e).__name__}: {e}"
        time.sleep(5 * attempt)
    raise RuntimeError(f"Databricks upload failed for {path}: {last}")


def _iso(v):
    if v in (None, ""):
        return ""
    if isinstance(v, datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc).isoformat()
    return str(v)


def upload_run(competitor: str, ts: datetime, items: list[dict], status: str, error: str | None,
               skipped: int = 0) -> str:
    """Upload one run's products and its status file. Returns the data file path."""
    base_dir = os.environ.get("DATABRICKS_UPLOAD_DIR", DEFAULT_DIR).rstrip("/")
    slug = "".join(c if c.isalnum() else "_" for c in competitor.lower())
    stamp = ts.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    data_path = f"{base_dir}/{slug}/{slug}_{stamp}.csv.gz"

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for it in items:
        w.writerow([
            competitor, it["sku"], it["name"], it.get("url") or "", it.get("currency") or "",
            it.get("site_category") or "", it.get("category") or "", it.get("my_category") or "",
            it.get("product_group") or "", "1" if it.get("key_item") else "0",
            it.get("retailer_code") or "", it.get("barcode") or "",
            it["normal_price"], "" if it.get("promo_price") is None else it["promo_price"],
            "" if it.get("in_stock") is None else ("1" if it["in_stock"] else "0"),
            _iso(it.get("scraped_at") or ts), it.get("offer_label") or "",
            _iso(it.get("offer_from")), _iso(it.get("offer_to")), "1" if it.get("offer_unknown") else "0",
        ])
    _put(data_path, gzip.compress(buf.getvalue().encode("utf-8")))

    manifest = {
        "competitor": competitor, "run_started_utc": _iso(ts), "uploaded_utc": _iso(datetime.now(timezone.utc)),
        "status": status, "items": len(items), "products_seen": len({i["sku"] for i in items}),
        "skipped": skipped, "error": (error or "")[:2000], "data_file": data_path,
        "source": "github-actions" if os.environ.get("GITHUB_ACTIONS") else os.environ.get("COMPUTERNAME", "local"),
    }
    _put(data_path.replace(".csv.gz", ".run.json"), json.dumps(manifest, indent=1).encode("utf-8"))
    return data_path
