"""One-off: copy the whole Supabase history to Databricks (or to local CSV files).

    python -m pricewatch.export_all              # every table -> exports/history/*.csv.gz, and uploaded
                                                 # to <DATABRICKS_UPLOAD_DIR>/history/ when DATABRICKS_* is set
    python -m pricewatch.export_all --local-only # only write the local files

Run it on the office PC (it uses DATABASE_URL and the DATABRICKS_* settings from .env).
Tables are read with COPY, so even large ones are quick. Nothing in Supabase is changed.
"""
from __future__ import annotations

import argparse
import gzip
import io
import os
import sys
from pathlib import Path

from . import databricks_sink, db

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--local-only", action="store_true", help="don't upload to Databricks")
    args = ap.parse_args(argv)

    conn = db.connect()
    with conn.cursor() as cur:
        cur.execute("""SELECT table_name FROM information_schema.tables
                       WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name""")
        tables = [r[0] for r in cur.fetchall()]
    out = ROOT / "exports" / "history"
    out.mkdir(parents=True, exist_ok=True)
    upload = (not args.local_only) and databricks_sink.configured()
    base = os.environ.get("DATABRICKS_UPLOAD_DIR", databricks_sink.DEFAULT_DIR).rstrip("/") + "/history"
    print(f"{len(tables)} tables; uploading to Databricks: {'yes, ' + base if upload else 'no'}")
    for t in tables:
        buf = io.StringIO()
        with conn.cursor() as cur:
            cur.copy_expert(f'COPY (SELECT * FROM public."{t}") TO STDOUT WITH CSV HEADER', buf)
        data = gzip.compress(buf.getvalue().encode("utf-8"))
        rows = max(buf.getvalue().count("\n") - 1, 0)
        (out / f"{t}.csv.gz").write_bytes(data)
        msg = f"  {t:24} {rows:>10,} rows  {len(data) / 1e6:6.1f} MB"
        if upload:
            databricks_sink._put(f"{base}/{t}.csv.gz", data)
            msg += "  uploaded"
        print(msg, flush=True)
    conn.close()
    print(f"Done. Local copies in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
