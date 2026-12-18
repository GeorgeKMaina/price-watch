"""Daily health check of the price-watch data, and a weekly summary of competitor moves.

    python -m pricewatch.health            # today's check (exit code 1 if something is wrong)
    python -m pricewatch.health --weekly   # also: what competitors did in the last 7 days

Read-only: it only queries the database.
"""
from __future__ import annotations

import argparse
import sys

from pricewatch.db import connect

SITES = ("Naivas", "Foodplus", "Quickmart")   # crawled daily (Carrefour is hand-saved pages)
# Longest normal gap since a site's last finished run. GitHub's scheduled runs often start hours
# late (05:00-16:00 Nairobi), so Naivas/Foodplus get more slack than Quickmart (PC, 10:00 daily).
MAX_AGE_HOURS = {"Naivas": 36, "Foodplus": 36, "Quickmart": 26}
MIN_OFFER_DETAILS = 20                        # fewer than this running = offer capture isn't working
PROMO_DROP_WARN = 0.40                        # running promos fell >40% below the 7-day median
DROP_WARN = 0.10                            # products seen fell >10% below the 7-day median
DB_LIMIT_MB = 500


def daily(cur) -> list[str]:
    problems = []
    cur.execute("SELECT now() AT TIME ZONE 'Africa/Nairobi'")
    now = cur.fetchone()[0]
    today = now.date()
    print(f"Price watch health check, {today:%a %d %b %Y}\n")
    print(f"{'Site':<10} {'Last run (Nairobi)':<18} {'Status':<8} {'Seen':>7} {'7-day median':>13} {'Changes':>8}")
    for site in SITES:
        cur.execute("""
            SELECT started_at AT TIME ZONE 'Africa/Nairobi', status, items_seen, items_changed, error
            FROM runs WHERE competitor = %s AND status <> 'running' ORDER BY started_at DESC LIMIT 1""", (site,))
        last = cur.fetchone()
        cur.execute("""
            SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY items_seen) FROM runs
            WHERE competitor = %s AND status = 'ok' AND items_seen > 1000
              AND started_at > now() - interval '8 days' AND started_at < now() - interval '20 hours'""", (site,))
        median = cur.fetchone()[0]
        if not last:
            problems.append(f"{site}: no runs at all")
            continue
        when, status, seen, changed, error = last
        print(f"{site:<10} {when:%d %b %H:%M}       {status:<8} {seen or 0:>7,} {median or 0:>13,.0f} {changed or 0:>8,}")
        hours = (now - when).total_seconds() / 3600
        if hours > MAX_AGE_HOURS[site]:
            problems.append(f"{site}: no run for {hours:.0f} hours (last one {when:%d %b %H:%M})")
        if status != "ok":
            problems.append(f"{site}: last run is '{status}'" + (f": {error[:200]}" if error else ""))
        if median and (seen or 0) < median * (1 - DROP_WARN):
            problems.append(f"{site}: last run saw only {seen or 0:,} products, usual is about {median:,.0f}")

    cur.execute("""SELECT retailer, count(*) FROM v_offers GROUP BY 1""")
    offers = dict(cur.fetchall())
    cur.execute("""SELECT p.competitor, count(*) FROM products p JOIN LATERAL (
                       SELECT promo_price FROM prices x WHERE x.product_id = p.id
                       ORDER BY x.observed_at DESC, x.id DESC LIMIT 1) l ON true
                   WHERE l.promo_price IS NOT NULL AND p.last_seen > now() - interval '3 days'
                   GROUP BY 1""")
    promos = dict(cur.fetchall())
    print("\nRunning now: " + ", ".join(f"{s} {promos.get(s, 0):,} promos / {offers.get(s, 0):,} offer details"
                                       for s in SITES))
    # a site hiding its promo prices for a while looks like thousands of promos ending at once
    cur.execute("""SELECT competitor, percentile_cont(0.5) WITHIN GROUP (ORDER BY n) FROM (
                       SELECT p.competitor, d.date, sum(d.on_promo) AS n
                       FROM v_daily_prices d JOIN products p ON p.id = d.product_id
                       WHERE d.date < %s AND d.date >= %s - 7 GROUP BY 1, 2) x GROUP BY 1""", (today, today))
    usual = {c: float(n) for c, n in cur.fetchall()}
    for s in SITES:
        if usual.get(s) and promos.get(s, 0) < usual[s] * (1 - PROMO_DROP_WARN):
            problems.append(f"{s}: only {promos.get(s, 0):,} promos running, usual is about {usual[s]:,.0f}. "
                            "Check a few products on the site: if they're still on promo, re-run this site")
        if not promos.get(s):
            problems.append(f"{s}: no promos recorded as running (unusual)")
        if offers.get(s, 0) < MIN_OFFER_DETAILS:
            problems.append(f"{s}: only {offers.get(s, 0)} offer details running (capture not working?)")

    cur.execute("SELECT pg_database_size(current_database()) / 1048576.0")
    mb = float(cur.fetchone()[0])
    print(f"Database size: {mb:,.0f} MB of {DB_LIMIT_MB} MB ({mb / DB_LIMIT_MB:.0%})")
    if mb > DB_LIMIT_MB * 0.8:
        problems.append(f"database is {mb:,.0f} MB, over 80% of the free {DB_LIMIT_MB} MB")
    return problems


def weekly(cur) -> None:
    print("\n=== Competitor moves, last 7 days ===")
    cur.execute("""
        SELECT p.competitor,
               count(*) FILTER (WHERE c.change_type = 'promo_start')  AS promos_started,
               count(*) FILTER (WHERE c.change_type = 'promo_end')    AS promos_ended,
               count(*) FILTER (WHERE c.change_type = 'increase')     AS price_rises,
               count(*) FILTER (WHERE c.change_type = 'decrease')     AS price_drops
        FROM v_price_changes c JOIN products p ON p.id = c.product_id
        WHERE c.date > current_date - 7 AND p.competitor = ANY(%s)
        GROUP BY 1 ORDER BY 1""", (list(SITES),))
    print(f"{'Site':<10} {'Promos started':>15} {'ended':>7} {'Price rises':>12} {'drops':>7}")
    for r in cur.fetchall():
        print(f"{r[0]:<10} {r[1]:>15,} {r[2]:>7,} {r[3]:>12,} {r[4]:>7,}")

    cur.execute("""
        SELECT p.competitor, split_part(p.site_category, ' > ', 1) AS dept, count(*)
        FROM v_price_changes c JOIN products p ON p.id = c.product_id
        WHERE c.date > current_date - 7 AND c.change_type = 'promo_start' AND p.competitor = ANY(%s)
        GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 8""", (list(SITES),))
    print("\nWhere promos started most:")
    for site, dept, n in cur.fetchall():
        print(f"  {site:<10} {dept or '(no category)':<40} {n:>5,}")

    cur.execute("""
        SELECT p.competitor, p.name, c.from_price, c.to_price, c.change_pct
        FROM v_price_changes c JOIN products p ON p.id = c.product_id
        WHERE c.date > current_date - 7 AND c.change_type = 'increase' AND p.competitor = ANY(%s)
          AND c.from_price >= 100
        ORDER BY c.change_pct DESC LIMIT 10""", (list(SITES),))
    print("\nBiggest normal-price rises:")
    for site, name, a, b, pct in cur.fetchall():
        print(f"  {site:<10} {name[:55]:<55} {a:>8,.0f} -> {b:>8,.0f}  (+{pct:.0f}%)")

    cur.execute("""
        SELECT p.competitor, p.name, pr.normal_price_at_start, pr.lowest_promo_price, pr.max_discount_pct
        FROM v_promotions pr JOIN products p ON p.id = pr.product_id
        WHERE pr.start_date > current_date - 7 AND pr.started_before_tracking = 'No'
          AND p.competitor = ANY(%s) AND pr.normal_price_at_start >= 100
        ORDER BY pr.max_discount_pct DESC LIMIT 10""", (list(SITES),))
    print("\nDeepest new promos:")
    for site, name, a, b, pct in cur.fetchall():
        print(f"  {site:<10} {name[:55]:<55} {a:>8,.0f} -> {b:>8,.0f}  (-{pct:.0f}%)")

    cur.execute("""
        SELECT retailer, pack_offer_type, name FROM v_pack_offers
        WHERE first_seen > now() - interval '7 days' AND listed_now
        ORDER BY retailer, pack_offer_type, name""")
    rows = cur.fetchall()
    print(f"\nNew pack offers ({len(rows)}):")
    for site, kind, name in rows[:25]:
        print(f"  {site:<10} {kind:<18} {name[:70]}")
    if len(rows) > 25:
        print(f"  ... and {len(rows) - 25} more")

    cur.execute("""
        SELECT retailer, offer_label, count(DISTINCT product_id) FROM v_offer_history h
        WHERE offer_label IS NOT NULL AND observed_at > now() - interval '7 days'
          AND NOT EXISTS (SELECT 1 FROM v_offer_history o WHERE o.retailer = h.retailer
                          AND o.offer_label = h.offer_label AND o.observed_at <= now() - interval '7 days')
        GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 15""")
    rows = cur.fetchall()
    print(f"\nNew campaigns / featured sections ({len(rows)}):")
    for site, label, n in rows:
        print(f"  {site:<10} {label[:60]:<60} {n:>5,} products")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weekly", action="store_true", help="add the 7-day competitor summary")
    args = ap.parse_args()
    conn = connect()
    try:
        with conn.cursor() as cur:
            problems = daily(cur)
            if args.weekly:
                weekly(cur)
    finally:
        conn.close()
    print()
    if problems:
        print("PROBLEMS:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
