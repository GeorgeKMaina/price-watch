"""Generate the Power BI project (PriceWatch.pbip) from code.

    python powerbi/build_pbip.py

Writes powerbi/PriceWatch/ : open PriceWatch.pbip in Power BI Desktop. It contains
  - the semantic model: 8 tables from Supabase (web API), the Date table, relationships,
    sort orders, formats and all measures from powerbi/measures.dax
  - the report, built around your item list (from the retailers' files, uniform names):
    item prices, item detail, daily prices, price changes, promotions, matching to check;
    then whole market, all website prices and scraper health for everything online
Re-run it after changing measures.dax or this file; it overwrites the generated folder.
"""
from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "PriceWatch"
MODEL = OUT / "PriceWatch.SemanticModel"
REPORT = OUT / "PriceWatch.Report"
SUPABASE_URL = "https://fqwcsdqynglagegumwdv.supabase.co"   # Project URL (not secret; the API key is never stored here)

NS = uuid.UUID("2b0f3a3c-6f0e-4d7e-9a77-5c1f00a1b2c3")   # stable ids -> clean diffs between builds


def uid(*parts: str) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def hexid(*parts: str) -> str:
    return uuid.uuid5(NS, "/".join(parts)).hex[:20]


def q(name: str) -> str:
    """TMDL object name, quoted when needed."""
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else "'" + name.replace("'", "''") + "'"


# ------------------------------------------------------------------ model: source tables
# (table name, view, [(column, model dataType, M type, format, hidden, sortBy)])
I, S, D, DT, N, B = "int64", "string", "dateTime", "dateTime", "double", "boolean"
TABLES = [
    ("Products", "v_products", [
        ("product_id", I, "Int64.Type", "0", True, None), ("competitor", S, "type text", None, False, None),
        ("sku", S, "type text", None, False, None), ("name", S, "type text", None, False, None),
        ("category", S, "type text", None, False, None), ("site_category", S, "type text", None, False, None),
        ("site_category_1", S, "type text", None, False, None), ("site_category_2", S, "type text", None, False, None),
        ("site_category_3", S, "type text", None, False, None), ("site_category_4", S, "type text", None, False, None),
        ("product_group", S, "type text", None, False, None),
        ("item", S, "type text", None, False, None), ("key_item", S, "type text", None, False, None),
        ("currency", S, "type text", None, False, None), ("url", S, "type text", None, False, None),
        ("first_seen", D, "type date", "dd mmm yyyy", False, None), ("last_seen", D, "type date", "dd mmm yyyy", False, None),
        ("days_tracked", I, "Int64.Type", "0", False, None), ("search_text", S, "type text", None, False, None),
        ("item_key", S, "type text", None, True, None), ("link_method", S, "type text", None, False, None),
        ("retailer_code", S, "type text", None, False, None)]),
    # your item list, built from the retailers' monthly files (one row per product, uniform name)
    ("Items", "v_items", [
        ("item_key", S, "type text", None, True, None), ("barcode", S, "type text", None, False, None),
        ("uniform_name", S, "type text", None, False, None), ("brand", S, "type text", None, False, None),
        ("supplier", S, "type text", None, False, None), ("all_suppliers", S, "type text", None, False, None),
        ("category_1", S, "type text", None, False, None), ("category_2", S, "type text", None, False, None),
        ("category_3", S, "type text", None, False, None), ("retailers_in_files", S, "type text", None, False, None),
        ("followed", S, "type text", None, False, None), ("retailers_linked", I, "Int64.Type", "0", False, None),
        ("supplier_group", S, "type text", None, False, None), ("ours", S, "type text", None, False, None),
        ("pack_size", N, "type number", "#,0.##", False, None), ("pack_unit", S, "type text", None, False, None),
        ("compare_group", S, "type text", None, False, None)]),
    # today's price of every linked item at every retailer (sql/insights.sql)
    ("ItemPrices", "v_item_prices", [
        ("item_key", S, "type text", None, True, None), ("retailer", S, "type text", None, False, None),
        ("product_id", I, "Int64.Type", "0", True, None), ("web_name", S, "type text", None, False, None),
        ("url", S, "type text", None, False, None), ("normal_price", N, "type number", "#,0", False, None),
        ("promo_price", N, "type number", "#,0", False, None), ("price_paid", N, "type number", "#,0", False, None),
        ("discount_pct", N, "type number", "0", False, None), ("in_stock", B, "type logical", None, False, None),
        ("normal_7d_ago", N, "type number", "#,0", False, None), ("change_7d_pct", N, "type number", "0.0", False, None),
        ("per_unit", N, "type number", "#,0", False, None), ("unit_label", S, "type text", None, False, None),
        ("compare_group", S, "type text", None, False, None), ("ours", B, "type logical", None, True, None),
        ("in_our_groups", B, "type logical", None, False, None), ("scope", S, "type text", None, False, None)]),
    # each of our items vs similar rivals (sql/insights.sql)
    ("Position", "v_position", [
        ("item_key", S, "type text", None, True, None), ("retailer", S, "type text", None, False, None),
        ("compare_group", S, "type text", None, False, None), ("our_price", N, "type number", "#,0", False, None),
        ("our_per_unit", N, "type number", "#,0", False, None), ("unit_label", S, "type text", None, False, None),
        ("rival_item_key", S, "type text", None, True, None), ("rival_name", S, "type text", None, False, None),
        ("rival_supplier", S, "type text", None, False, None), ("rival_price", N, "type number", "#,0", False, None),
        ("rival_per_unit", N, "type number", "#,0", False, None), ("gap_pct", N, "type number", "0", False, None),
        ("rivals", I, "Int64.Type", "0", False, None), ("cheaper_rivals", I, "Int64.Type", "0", False, None),
        ("rival_median_per_unit", N, "type number", "#,0", False, None), ("gap_vs_median_pct", N, "type number", "0", False, None)]),
    # the ranked "needs action" list (sql/insights.sql)
    ("Actions", "v_actions", [
        ("action_id", I, "Int64.Type", "0", True, None), ("priority", I, "Int64.Type", "0", True, None),
        ("action_type", S, "type text", None, False, None), ("retailer", S, "type text", None, False, None),
        ("category", S, "type text", None, False, None), ("item_key", S, "type text", None, True, None),
        ("item_name", S, "type text", None, False, None), ("supplier", S, "type text", None, False, None),
        ("headline", S, "type text", None, False, None), ("detail", S, "type text", None, False, None),
        ("metric_pct", N, "type number", "0.0", False, None), ("since", D, "type date", "dd mmm yyyy", False, None),
        ("priority_label", S, "type text", None, False, None)]),
    # file items not yet matched to a website product, with the best website candidates
    ("MatchReview", "v_match_review", [
        ("retailer", S, "type text", None, False, None), ("retailer_code", S, "type text", None, False, None),
        ("item_key", S, "type text", None, True, None), ("uniform_name", S, "type text", None, False, None),
        ("retailer_name", S, "type text", None, False, None), ("rank", I, "Int64.Type", "0", False, None),
        ("web_sku", S, "type text", None, False, None), ("web_name", S, "type text", None, False, None),
        ("web_url", S, "type text", None, False, None), ("score", N, "type number", "0.00", False, None)]),
    ("DailyPrices", "v_daily_prices", [
        ("product_id", I, "Int64.Type", "0", True, None), ("date", D, "type date", "dd mmm yyyy", False, None),
        ("normal_price", N, "type number", "#,0", False, None), ("promo_price", N, "type number", "#,0", False, None),
        ("effective_price", N, "type number", "#,0", False, None), ("on_promo", I, "Int64.Type", "0", False, None),
        ("promo_discount_pct", N, "type number", "0.0", False, None), ("in_stock", I, "Int64.Type", "0", False, None)]),
    ("PricePeriods", "v_price_periods", [
        ("product_id", I, "Int64.Type", "0", True, None), ("valid_from", D, "type date", "dd mmm yyyy", False, None),
        ("valid_to", D, "type date", "dd mmm yyyy", False, None), ("normal_price", N, "type number", "#,0", False, None),
        ("promo_price", N, "type number", "#,0", False, None), ("effective_price", N, "type number", "#,0", False, None),
        ("on_promo", I, "Int64.Type", "0", False, None), ("in_stock", I, "Int64.Type", "0", False, None)]),
    ("PriceChanges", "v_price_changes", [
        ("product_id", I, "Int64.Type", "0", True, None), ("date", D, "type date", "dd mmm yyyy", False, None),
        ("change_type", S, "type text", None, False, None), ("change_label", S, "type text", None, False, "change_order"),
        ("change_order", I, "Int64.Type", "0", True, None), ("from_price", N, "type number", "#,0", False, None),
        ("to_price", N, "type number", "#,0", False, None), ("change_pct", N, "type number", "0.0", False, None)]),
    ("Promotions", "v_promotions", [
        ("promo_id", I, "Int64.Type", "0", True, None), ("product_id", I, "Int64.Type", "0", True, None),
        ("promo_no", I, "Int64.Type", "0", False, None), ("start_date", D, "type date", "dd mmm yyyy", False, None),
        ("last_promo_date", D, "type date", "dd mmm yyyy", False, None), ("ended_on", D, "type date", "dd mmm yyyy", False, None),
        ("days_on_promo", I, "Int64.Type", "0", False, None), ("ongoing", S, "type text", None, False, None),
        ("started_before_tracking", S, "type text", None, False, None), ("normal_price_at_start", N, "type number", "#,0", False, None),
        ("lowest_promo_price", N, "type number", "#,0", False, None), ("avg_discount_pct", N, "type number", "0.0", False, None),
        ("max_discount_pct", N, "type number", "0.0", False, None), ("days_since_previous_promo", I, "Int64.Type", "0", False, None),
        ("promo_period", S, "type text", None, False, None), ("start_weekday", S, "type text", None, False, "start_weekday_no"),
        ("start_weekday_no", I, "Int64.Type", "0", True, None), ("discount_band", S, "type text", None, False, None),
        ("offer_label", S, "type text", None, False, None)]),
    # today's shelf per retailer: price, place in the retailer's own category, offers, promo record (sql/shelf.sql)
    ("Shelf", "v_shelf", [
        ("product_id", I, "Int64.Type", "0", True, None), ("retailer", S, "type text", None, False, None),
        ("cat_1", S, "type text", None, False, None), ("cat_2", S, "type text", None, False, None),
        ("cat_3", S, "type text", None, False, None), ("cat_4", S, "type text", None, False, None),
        ("site_category", S, "type text", None, False, None), ("name", S, "type text", None, False, None),
        ("url", S, "type text", None, False, None), ("normal_price", N, "type number", "#,0", False, None),
        ("promo_price", N, "type number", "#,0", False, None), ("price_paid", N, "type number", "#,0", False, None),
        ("discount_pct", N, "type number", "0", False, None), ("on_promo", S, "type text", None, False, None),
        ("in_stock", S, "type text", None, False, None), ("pack_size", N, "type number", "#,0.##", False, None),
        ("pack_unit", S, "type text", None, False, None), ("per_unit", N, "type number", "#,0", False, None),
        ("unit_label", S, "type text", None, False, None), ("offer_label", S, "type text", None, False, None),
        ("offer_ends", D, "type date", "dd mmm yyyy", False, None), ("days_left", I, "Int64.Type", "0", False, None),
        ("pack_offer_type", S, "type text", None, False, None), ("promo_since", D, "type date", "dd mmm yyyy", False, None),
        ("promo_days_so_far", I, "Int64.Type", "0", False, None), ("promos_90d", I, "Int64.Type", "0", False, None),
        ("promo_days_90d", I, "Int64.Type", "0", False, None), ("last_promo_ended", D, "type date", "dd mmm yyyy", False, None),
        ("normal_30d_ago", N, "type number", "#,0", False, None), ("change_30d_pct", N, "type number", "0.0", False, None),
        ("ours", S, "type text", None, False, None), ("supplier", S, "type text", None, False, None),
        ("products_in_category", I, "Int64.Type", "0", False, None), ("price_rank", I, "Int64.Type", "0", False, None),
        ("price_position", S, "type text", None, False, None), ("per_unit_rank", I, "Int64.Type", "0", False, None),
        ("per_unit_position", S, "type text", None, False, None)]),
    # offers built into the pack ("Buy 2 get 1 free", "+50% extra"), read from product names
    ("PackOffers", "v_pack_offers", [
        ("product_id", I, "Int64.Type", "0", True, None), ("retailer", S, "type text", None, False, None),
        ("name", S, "type text", None, False, None), ("site_category", S, "type text", None, False, None),
        ("pack_offer_type", S, "type text", None, False, None),
        ("first_seen", DT, "type datetimezone", "dd mmm yyyy", False, None),
        ("last_seen", DT, "type datetimezone", "dd mmm yyyy", False, None),
        ("listed_now", B, "type logical", None, False, None)]),
    # offer details over time: campaign / offer section and planned end, one row per change
    ("OfferHistory", "v_offer_history", [
        ("retailer", S, "type text", None, False, None), ("product_id", I, "Int64.Type", "0", True, None),
        ("name", S, "type text", None, False, None), ("site_category", S, "type text", None, False, None),
        ("observed_at", DT, "type datetimezone", "dd mmm yyyy", False, None), ("offer_label", S, "type text", None, False, None),
        ("offer_from", DT, "type datetimezone", "dd mmm yyyy", False, None),
        ("offer_to", DT, "type datetimezone", "dd mmm yyyy", False, None),
        ("offer_ended", B, "type logical", None, False, None)]),
    ("ScraperRuns", "v_scraper_runs", [
        ("competitor", S, "type text", None, False, None), ("started_at", DT, "type datetimezone", "dd mmm yyyy hh:nn", False, None),
        ("finished_at", DT, "type datetimezone", "dd mmm yyyy hh:nn", False, None), ("status", S, "type text", None, False, None),
        ("items_seen", I, "Int64.Type", "#,0", False, None), ("items_changed", I, "Int64.Type", "#,0", False, None),
        ("error", S, "type text", None, False, None)]),
]
DATE_ONLY = {"type date"}

RELATIONSHIPS = [
    ("Products", "item_key", "Items", "item_key"),
    ("MatchReview", "item_key", "Items", "item_key"),
    ("ItemPrices", "item_key", "Items", "item_key"),
    ("Position", "item_key", "Items", "item_key"),
    ("DailyPrices", "product_id", "Products", "product_id"),
    ("PricePeriods", "product_id", "Products", "product_id"),
    ("PriceChanges", "product_id", "Products", "product_id"),
    ("Promotions", "product_id", "Products", "product_id"),
    ("Shelf", "product_id", "Products", "product_id"),
    ("PackOffers", "product_id", "Products", "product_id"),
    ("OfferHistory", "product_id", "Products", "product_id"),
    ("DailyPrices", "date", "Date", "Date"),
    ("PriceChanges", "date", "Date", "Date"),
    ("Promotions", "start_date", "Date", "Date"),
]

DATE_COLUMNS = [  # (name, dataType, format, hidden, sortBy)
    ("Date", "dateTime", "dd mmm yyyy", False, None), ("Year", "int64", "0", False, None),
    ("Month", "string", None, False, "Month Sort"), ("Month Sort", "int64", "0", True, None),
    ("Week Start", "dateTime", "dd mmm yyyy", False, None), ("Weekday", "string", None, False, "Weekday No"),
    ("Weekday No", "int64", "0", True, None), ("Days Ago", "int64", "0", False, None),
    ("Day Label", "string", None, False, "Days Ago"),
]


ORDER_BY = {"v_products": "product_id", "v_daily_prices": "product_id,date", "v_price_periods": "product_id,valid_from",
            "v_price_changes": "product_id,date,change_order", "v_promotions": "promo_id", "v_scraper_runs": "started_at",
            "v_items": "item_key", "v_match_review": "retailer,retailer_code,rank",
            "v_item_prices": "item_key,retailer", "v_position": "item_key,retailer", "v_actions": "priority,action_id",
            "v_shelf": "product_id", "v_pack_offers": "product_id", "v_offer_history": "product_id,observed_at"}
BY_DAY = {"v_daily_prices"}   # read one day at a time (see m_source)


def m_source(view: str, cols) -> str:
    """Read a reporting view through Supabase's web API (HTTPS), page by page.

    The read-only API key is NOT in this file: Power BI asks for it once ("Web API" credential)
    and keeps it in its own credential store; it is sent as the apikey query parameter.
    """
    types = ",\n".join(f'        {{"{c}", {mt}}}' for c, _, mt, *_ in cols)
    names = ", ".join(f'"{c}"' for c, *_ in cols)
    tail = (
        f"    Columns = {{{names}}},\n"
        "    Data = if List.IsEmpty(Rows) then #table(Columns, {}) else Table.FromRecords(Rows, Columns, MissingField.UseNull),\n"
        "    Typed = Table.TransformColumnTypes(Data, {\n"
        f"{types}\n"
        '    }, "en-US")\n'
        "in\n"
        "    Typed"
    )
    if view in BY_DAY:
        # Big day-by-day table: read one day at a time, so no request has to skip past hundreds of
        # thousands of rows (deep pages get slow, and the API stops any query after 3 seconds).
        return (
            "let\n"
            "    Get = (q as record) as list =>\n"
            "        Json.Document(Web.Contents(SupabaseUrl, [\n"
            f'            RelativePath = "rest/v1/{view}", Query = q,\n'
            '            ApiKeyName = "apikey", Headers = [Accept = "application/json"]])),\n'
            "    GetPage = (day as text, offset as number) as list =>\n"
            f'        Get([select = "*", #"date" = "eq." & day, order = "product_id", offset = Text.From(offset), limit = "10000"]),\n'
            "    GetDay = (day as text) as list => List.Combine(List.Generate(\n"
            "        () => [offset = 0, rows = GetPage(day, 0)],\n"
            "        each List.Count([rows]) > 0,\n"
            "        each [offset = [offset] + List.Count([rows]), rows = GetPage(day, [offset] + List.Count([rows]))],\n"
            "        each [rows])),\n"
            "    First = Get([select = \"date\", order = \"date\", limit = \"1\"]),\n"
            "    Today = Date.From(DateTimeZone.SwitchZone(DateTimeZone.UtcNow(), 3)),\n"
            "    FirstDay = if List.IsEmpty(First) then Today else Date.FromText(First{0}[date]),\n"
            "    Days = List.Transform({0 .. Duration.Days(Today - FirstDay) + 1},\n"
            '        each Date.ToText(Date.AddDays(FirstDay, _), "yyyy-MM-dd")),\n'
            "    Rows = List.Combine(List.Transform(Days, GetDay)),\n"
            + tail
        )
    return (
        "let\n"
        "    GetPage = (offset as number) as list =>\n"
        "        Json.Document(Web.Contents(SupabaseUrl, [\n"
        f'            RelativePath = "rest/v1/{view}",\n'
        f'            Query = [select = "*", order = "{ORDER_BY[view]}", offset = Text.From(offset), limit = "10000"],\n'
        '            ApiKeyName = "apikey",\n'
        '            Headers = [Accept = "application/json"]\n'
        "        ])),\n"
        "    // keep asking for the next page until one comes back empty (works whatever Supabase's Max rows is)\n"
        "    Pages = List.Generate(\n"
        "        () => [offset = 0, rows = GetPage(0)],\n"
        "        each List.Count([rows]) > 0,\n"
        "        each [offset = [offset] + List.Count([rows]), rows = GetPage([offset] + List.Count([rows]))],\n"
        "        each [rows]),\n"
        "    Rows = List.Combine(Pages),\n"
        + tail
    )


def indent(text: str, tabs: int) -> str:
    return "\n".join(("\t" * tabs + line) if line.strip() else "" for line in text.splitlines())


def column_tmdl(table, name, dtype, fmt, hidden, sort_by, source, date_only=False, calculated=False) -> str:
    lines = [f"\tcolumn {q(name)}", f"\t\tdataType: {dtype}"]
    if calculated:
        lines.append("\t\tisDataTypeInferred")
    if hidden:
        lines.append("\t\tisHidden")
    if fmt:
        lines.append(f"\t\tformatString: {fmt}")
    lines.append(f"\t\tlineageTag: {uid(table, 'col', name)}")
    lines.append("\t\tsummarizeBy: none")
    lines.append(f"\t\tsourceColumn: {source}")
    if sort_by:
        lines.append(f"\t\tsortByColumn: {q(sort_by)}")
    lines.append("")
    lines.append("\t\tannotation SummarizationSetBy = Automatic")
    if date_only:
        lines.append("")
        lines.append("\t\tannotation UnderlyingDateTimeDataType = Date")
    return "\n".join(lines) + "\n"


def source_table_tmdl(table, view, cols) -> str:
    out = [f"table {table}", f"\tlineageTag: {uid(table)}", ""]
    for c, dtype, mt, fmt, hidden, sort_by in cols:
        out.append(column_tmdl(table, c, dtype, fmt, hidden, sort_by, c, date_only=(mt in DATE_ONLY)))
    out.append(f"\tpartition {table} = m")
    out.append("\t\tmode: import")
    out.append("\t\tsource =")
    out.append(indent(m_source(view, cols), 4))
    out.append("")
    out.append("\tannotation PBI_ResultType = Table")
    return "\n".join(out) + "\n"


def parse_measures() -> tuple[str, list[tuple[str, str]]]:
    """(Date table DAX, [(measure name, DAX)]) from measures.dax."""
    text = (HERE / "measures.dax").read_text(encoding="utf-8").splitlines()
    head = re.compile(r"^([A-Za-z][^=]*?) =\s*$")
    items, name, body = [], None, []
    for line in text:
        m = head.match(line)
        if m and not line.startswith((" ", "VAR ", "RETURN")):
            if name:
                items.append((name, body))
            name, body = m.group(1).strip(), []
        elif name is not None:
            body.append(line)
    if name:
        items.append((name, body))
    clean = []
    for n, b in items:
        while b and (not b[-1].strip() or b[-1].lstrip().startswith("//")):
            b.pop()
        clean.append((n, "\n".join(b)))
    date_dax = next(b for n, b in clean if n == "Date")
    return date_dax, [(n, b) for n, b in clean if n != "Date"]


COUNT_MEASURES = {"Shelf Products", "Shelf On Promo", "Shelf With Offer", "Shelf Ending In 7 Days", "Shelf Pack Offers",
                  "Shelf Our Products", "Shelf Price Rises 30d", "Shelf Promo Days 90d", "Pack Offers Listed",
                  "Pack Offers Gone", "Promos Started 30d"}
TEXT_MEASURES = {"Shelf Cheapest", "Shelf Dearest", "Shelf Cheapest Per Unit", "Shelf Place In Category",
                 "Shelf Row Colour", "Shelf Per Unit Colour", "Shelf Ours Colour"}


def measure_format(name: str) -> str | None:
    if name in COUNT_MEASURES:
        return "#,0"
    if name in TEXT_MEASURES:
        return None
    if name.endswith("%") or "%" in name:
        return "0.0%"
    if any(k in name for k in ("Price", "Marker", "Cheapest In Group")) and "Detail" not in name and "Colour" not in name \
            and "Direction" not in name and "Competitor" not in name and "Signal" not in name:
        return "#,0"
    if name.startswith(("Items ", "Retailers ", "Act Now", "This Week", "Retailer Gaps", "Rival Promos", "Our Price Moves",
                        "Rival Price Moves", "Listings", "Out Of Stock", "Rival Listings")):
        return "#,0"
    if name in ("Latest Date", "Last Promo Start"):
        return "dd mmm yyyy"
    if name == "Last Run":
        return "dd mmm yyyy hh:nn"
    if name.startswith(("Avg Promo Length", "Avg Days Between", "Price Moves")):
        return "0.0"
    if any(k in name for k in ("Increases", "Drops", "Started", "Ended", "Changes", "On Promo Now", "Tracked",
                               "Times On Promo", "Promo Days", "Running Now", "Listings", "Failed", "Seen", "Delisted")):
        return "#,0"
    return None


def date_table_tmdl(date_dax: str) -> str:
    out = ["table Date", f"\tlineageTag: {uid('Date')}", "\tdataCategory: Time", ""]
    for name, dtype, fmt, hidden, sort_by in DATE_COLUMNS:
        col = column_tmdl("Date", name, dtype, fmt, hidden, sort_by, f"[{name}]",
                          date_only=(dtype == "dateTime"), calculated=True)
        if name == "Date":
            col = col.replace("\t\tdataType: dateTime\n", "\t\tdataType: dateTime\n\t\tisKey\n")
        out.append(col)
    out.append("\tpartition Date = calculated")
    out.append("\t\tmode: import")
    out.append("\t\tsource =")
    out.append(indent(date_dax, 4))
    out.append("")
    out.append("\tannotation PBI_Id = " + uuid.uuid5(NS, "dateid").hex)
    return "\n".join(out) + "\n"


def metrics_table_tmdl(measures) -> str:
    out = ["table Metrics", f"\tlineageTag: {uid('Metrics')}", ""]
    for name, dax in measures:
        out.append(f"\tmeasure {q(name)} =")
        out.append(indent(dax, 3))
        fmt = measure_format(name)
        if fmt:
            out.append(f"\t\tformatString: {fmt}")
        out.append(f"\t\tlineageTag: {uid('Metrics', 'm', name)}")
        out.append("")
    out.append("\tcolumn Hidden")
    out.append("\t\tdataType: int64")
    out.append("\t\tisHidden")
    out.append("\t\tisDataTypeInferred")
    out.append(f"\t\tlineageTag: {uid('Metrics', 'col')}")
    out.append("\t\tsummarizeBy: none")
    out.append("\t\tsourceColumn: [Hidden]")
    out.append("")
    out.append("\t\tannotation SummarizationSetBy = Automatic")
    out.append("")
    out.append("\tpartition Metrics = calculated")
    out.append("\t\tmode: import")
    out.append('\t\tsource = ROW("Hidden", 0)')
    out.append("")
    return "\n".join(out) + "\n"


def build_model():
    date_dax, measures = parse_measures()
    d = MODEL / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    write_json(MODEL / ".platform", platform("SemanticModel", "PriceWatch"))
    write_json(MODEL / "definition.pbism", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.1", "settings": {}})
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1601\n\n", encoding="utf-8")
    names = [t[0] for t in TABLES] + ["Date", "Metrics"]
    model = ["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
             "\tdiscourageImplicitMeasures", "\tsourceQueryCulture: en-US", "\tdataAccessOptions",
             "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "",
             "annotation __PBI_TimeIntelligenceEnabled = 0", "",
             'annotation PBI_QueryOrder = ["SupabaseUrl",' + ",".join(f'"{t[0]}"' for t in TABLES) + "]", ""]
    model += [f"ref table {q(n)}" for n in names]
    (d / "model.tmdl").write_text("\n".join(model) + "\n", encoding="utf-8")
    (d / "expressions.tmdl").write_text(
        "/// Supabase Project URL (Project Settings > API). The read-only API key is entered as a\n"
        "/// 'Web API' credential when Power BI asks, and is never saved in these files.\n"
        f'expression SupabaseUrl = "{SUPABASE_URL}" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]\n'
        f"\tlineageTag: {uid('SupabaseUrl')}\n\n"
        "\tannotation PBI_ResultType = Text\n", encoding="utf-8")
    for table, view, cols in TABLES:
        (d / "tables" / f"{table}.tmdl").write_text(source_table_tmdl(table, view, cols), encoding="utf-8")
    (d / "tables" / "Date.tmdl").write_text(date_table_tmdl(date_dax), encoding="utf-8")
    (d / "tables" / "Metrics.tmdl").write_text(metrics_table_tmdl(measures), encoding="utf-8")
    rel = []
    for ft, fc, tt, tc in RELATIONSHIPS:
        rel += [f"relationship {uid('rel', ft, fc, tt)}", f"\tfromColumn: {q(ft)}.{q(fc)}", f"\ttoColumn: {q(tt)}.{q(tc)}", ""]
    (d / "relationships.tmdl").write_text("\n".join(rel), encoding="utf-8")
    return [n for n, _ in measures]


# ------------------------------------------------------------------ report
def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def platform(kind: str, name: str) -> dict:
    return {"$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
            "metadata": {"type": kind, "displayName": name},
            "config": {"version": "2.0", "logicalId": uid("platform", kind)}}


def col(table, name):
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def meas(name):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "Metrics"}}, "Property": name}}


def proj(field, display=None):
    kind = "Measure" if "Measure" in field else "Column"
    entity = field[kind]["Expression"]["SourceRef"]["Entity"]
    prop = field[kind]["Property"]
    p = {"field": field, "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def title(text):
    return {"title": [{"properties": {"show": lit("true"), "text": lit("'" + text.replace("'", "''") + "'")}}]}


class Page:
    def __init__(self, key, name, filters=None):
        self.key, self.name, self.id, self.visuals, self.z = key, name, hexid("page", key), [], 0
        self.filters = filters or []

    def add(self, vtype, x, y, w, h, roles: dict, heading=None, sort=None, objects=None, filters=None):
        self.z += 1000
        vid = hexid("visual", self.key, str(len(self.visuals)))
        visual = {"visualType": vtype, "query": {"queryState": {
            role: {"projections": [proj(*f) if isinstance(f, tuple) else proj(f) for f in fields]}
            for role, fields in roles.items()}}, "drillFilterOtherVisuals": True}
        if sort:
            field, direction = sort
            visual["query"]["sortDefinition"] = {"sort": [{"field": field, "direction": direction}], "isDefaultSort": True}
        if objects:
            visual["objects"] = objects
        if heading:
            visual["visualContainerObjects"] = title(heading)
        container = {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json",
                     "name": vid, "position": {"x": x, "y": y, "z": self.z, "width": w, "height": h, "tabOrder": self.z},
                     "visual": visual}
        if filters:
            container["filterConfig"] = {"filters": filters}
        self.visuals.append(container)

    # common pieces ------------------------------------------------------------------
    def slicer(self, x, y, w, h, field, heading, dropdown=True, mode=None, buttons=False, single=False):
        """field may be a list (a category tree: level 1 > level 2 > level 3).
        single=True: exactly one value is always picked (e.g. one retailer at a time)."""
        fields = field if isinstance(field, list) else [field]
        objects = {"general": [{"properties": {"selfFilterEnabled": lit("true")}}]}
        if buttons:   # a row of buttons, one per value
            objects = {"general": [{"properties": {"orientation": lit("1D")}}],
                       "data": [{"properties": {"mode": lit("'Basic'")}}],
                       "selection": [{"properties": {"selectAllCheckboxEnabled": lit("true")}}]}
        elif mode or dropdown:
            objects["data"] = [{"properties": {"mode": lit(f"'{mode or 'Dropdown'}'")}}]
        if single:
            objects["selection"] = [{"properties": {"singleSelect": lit("true"), "strictSingleSelect": lit("true")}}]
        objects["header"] = [{"properties": {"show": lit("false")}}]   # the visual title names it already
        self.add("slicer", x, y, w, h, {"Values": fields}, heading=heading, objects=objects)

    def header(self, title_text, subtitle):
        """Page title + one line saying what the page answers."""
        self.z += 1000
        runs = [{"textRuns": [{"value": title_text, "textStyle": {"fontWeight": "bold", "fontSize": "18pt", "color": "#1F2D3D"}}]},
                {"textRuns": [{"value": subtitle, "textStyle": {"fontSize": "10pt", "color": "#6B7280"}}]}]
        self.visuals.append({
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json",
            "name": hexid("visual", self.key, "header"),
            "position": {"x": 10, "y": 4, "z": self.z, "width": 1260, "height": 52, "tabOrder": self.z},
            "visual": {"visualType": "textbox", "objects": {"general": [{"properties": {"paragraphs": runs}}]},
                       "visualContainerObjects": {"background": [{"properties": {"show": lit("false")}}],
                                                  "border": [{"properties": {"show": lit("false")}}]}}})

    def item_slicers(self, y=10):
        """The pickers on every 'your items' page."""
        self.slicer(10, y, 380, 60, col("Products", "competitor"), "Retailer", buttons=True)
        self.slicer(400, y, 230, 60, col("Items", "supplier"), "Supplier")
        self.slicer(640, y, 250, 60, [col("Items", "category_1"), col("Items", "category_2"), col("Items", "category_3")],
                    "Category (click > to open)")
        self.slicer(900, y, 160, 60, col("Items", "brand"), "Brand")
        self.slicer(1070, y, 200, 60, col("Items", "uniform_name"), "Item (type to search)")

    def card(self, x, y, w, h, measure, label):
        self.add("card", x, y, w, h, {"Values": [(meas(measure), label)]})

    def standard_slicers(self, y=10):
        self.slicer(10, y, 300, 60, col("Products", "search_text"), "Search products")
        self.slicer(320, y, 230, 60, col("Products", "competitor"), "Competitor")
        self.slicer(560, y, 230, 60, col("Products", "site_category_1"), "Site category")
        self.slicer(800, y, 230, 60, col("Products", "category"), "Your category")
        self.slicer(1040, y, 230, 60, col("Products", "key_item"), "Key items only")


def days_ago_filter(max_days: int):
    return [{"name": hexid("filter", "daysago"), "field": col("Date", "Days Ago"), "type": "Advanced",
             "filter": {"Version": 2, "From": [{"Name": "d", "Entity": "Date", "Type": 0}],
                        "Where": [{"Condition": {"Comparison": {"ComparisonKind": 4,
                                                                "Left": {"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": "Days Ago"}},
                                                                "Right": {"Literal": {"Value": f"{max_days}L"}}}}}]},
             "howCreated": "User"}]


def followed_filter():
    """Page filter: only items you follow (config/watchlist.csv; empty watchlist = every item)."""
    return [{"name": hexid("filter", "followed"), "field": col("Items", "followed"), "type": "Categorical",
             "filter": {"Version": 2, "From": [{"Name": "i", "Entity": "Items", "Type": 0}],
                        "Where": [{"Condition": {"In": {
                            "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "i"}}, "Property": "followed"}}],
                            "Values": [[{"Literal": {"Value": "'Yes'"}}]]}}}]},
             "howCreated": "User"}]


def cmp_filter(key, table, column, kind, value_literal):
    """Visual/page filter: table[column] <kind> value. kind: 0 =, 1 >, 2 >=, 3 <, 4 <=."""
    return {"name": hexid("filter", key), "field": col(table, column), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {"ComparisonKind": kind,
                                                               "Left": {"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": column}},
                                                               "Right": {"Literal": {"Value": value_literal}}}}}]},
            "howCreated": "User"}


def in_filter(key, table, column, values):
    """Visual/page filter: table[column] is one of values (text)."""
    return {"name": hexid("filter", key), "field": col(table, column), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"In": {
                           "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": column}}],
                           "Values": [[{"Literal": {"Value": "'" + v.replace("'", "''") + "'"}}] for v in values]}}}]},
            "howCreated": "User"}


def ours_filter(key="ours"):
    return in_filter(key, "Items", "ours", ["Ours"])


def colour_cols(*rules):
    """Conditional formatting of table columns: rules = (queryRef like "Shelf.price_paid", colour measure, prop)."""
    return {"values": [{"properties": {prop: {"solid": {"color": {"expr": meas(measure)}}}},
                        "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": ref}}
                       for ref, measure, prop in rules]}


def not_blank_filter(key, table, column):
    """Visual filter: table[column] is not blank."""
    return {"name": hexid("filter", key), "field": col(table, column), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"Not": {"Expression": {"Comparison": {
                           "ComparisonKind": 0,
                           "Left": {"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": column}},
                           "Right": {"Literal": {"Value": "null"}}}}}}}]},
            "howCreated": "User"}


SITES = ["Foodplus", "Naivas", "Quickmart"]   # retailers crawled daily (Carrefour: hand-saved pages)
CAT_TREE = [col("Products", f"site_category_{i}") for i in (1, 2, 3, 4)]


def retailer_pages() -> list[Page]:
    """Per-retailer pages: one retailer at a time, in that retailer's own category tree."""
    pages = []
    sites = [in_filter("sites", "Products", "competitor", SITES)]

    def pickers(p, third=None):
        p.slicer(10, 60, 330, 56, col("Products", "competitor"), "Retailer (one at a time)", buttons=True, single=True)
        p.slicer(350, 60, 380, 56, CAT_TREE, "Their category (click > to open)")
        if third:
            p.slicer(740, 60, 230, 56, *third)
        p.slicer(980 if third else 740, 60, 290 if third else 530, 56, col("Products", "search_text"), "Search products")

    # ---------- A. the shelf: price ladder in the retailer's own category ----------
    p = Page("shelf", "Retailer shelf", sites); pages.append(p)
    p.header("Retailer shelf: who is cheapest, who is dearest",
             "Pick a retailer, then one of its categories · green = cheapest, red = dearest (price paid, and per kg / litre / piece) · green names = ours")
    pickers(p, (col("Shelf", "on_promo"), "On promo now", True, None, True))
    for i, (m, label, w) in enumerate([("Shelf Products", "Products on shelf", 150), ("Shelf On Promo %", "On promo now", 150),
                                       ("Shelf Median Price", "Median price (KES)", 150), ("Shelf Our Products", "Ours on shelf", 150)]):
        p.card(10 + i * 158, 124, w, 84, m, label)
    for i, (m, label) in enumerate([("Shelf Cheapest", "Cheapest"), ("Shelf Dearest", "Dearest"),
                                    ("Shelf Cheapest Per Unit", "Best value (per unit)")]):
        p.card(642 + i * 210, 124, 202, 84, m, label)
    p.add("tableEx", 10, 216, 1260, 494,
          {"Values": [(col("Shelf", "name"), "Product"), (col("Shelf", "price_position"), "Position"),
                      (col("Shelf", "price_paid"), "Price paid"), (col("Shelf", "normal_price"), "Normal"),
                      (col("Shelf", "discount_pct"), "Promo %"), (col("Shelf", "per_unit"), "Per unit"),
                      (col("Shelf", "unit_label"), "Unit"), (col("Shelf", "per_unit_position"), "Value"),
                      (col("Shelf", "offer_label"), "Offer / campaign"), (col("Shelf", "days_left"), "Days left"),
                      (col("Shelf", "pack_offer_type"), "Pack offer"), (col("Shelf", "promo_since"), "On promo since"),
                      (col("Shelf", "promos_90d"), "Promos (90d)"), (col("Shelf", "change_30d_pct"), "Normal price 30d %"),
                      (col("Shelf", "in_stock"), "In stock"), (col("Shelf", "site_category"), "Category")]},
          heading="Price ladder: cheapest first",
          sort=(col("Shelf", "price_paid"), "Ascending"),
          objects=colour_cols(("Shelf.price_paid", "Shelf Row Colour", "backColor"),
                              ("Shelf.per_unit", "Shelf Per Unit Colour", "backColor"),
                              ("Shelf.name", "Shelf Ours Colour", "fontColor")))

    # ---------- B. promos: running now, and every promo episode ----------
    p = Page("retailpromos", "Retailer promos", sites); pages.append(p)
    p.header("Retailer promos: what's on promo, since when, how deep",
             "Pick a retailer and category · promo start/end/length come from the daily prices; offer labels from Dec 2026")
    pickers(p, (col("Promotions", "ongoing"), "Running now?", True, None, True))
    for i, (m, label) in enumerate([("Shelf On Promo", "On promo now"), ("Shelf On Promo %", "Share of shelf on promo"),
                                    ("Shelf Avg Discount %", "Average discount now"), ("Promos Started 30d", "Promos started (30 days)"),
                                    ("Avg Promo Length (days)", "Average promo length (days)"), ("Shelf Ending In 7 Days", "Offers ending in 7 days")]):
        p.card(10 + i * 212, 124, 202, 84, m, label)
    p.add("barChart", 10, 216, 400, 494,
          {"Category": CAT_TREE, "Y": [(meas("Shelf On Promo"), "On promo now")]},
          heading="Promos running now, by category (double-click to drill down)",
          sort=(meas("Shelf On Promo"), "Descending"))
    p.add("tableEx", 420, 216, 850, 240,
          {"Values": [(col("Shelf", "name"), "Product"), (col("Shelf", "normal_price"), "Normal"),
                      (col("Shelf", "promo_price"), "Promo"), (col("Shelf", "discount_pct"), "Discount %"),
                      (col("Shelf", "promo_since"), "Since"), (col("Shelf", "promo_days_so_far"), "Days so far"),
                      (col("Shelf", "offer_label"), "Offer / campaign"), (col("Shelf", "offer_ends"), "Ends"),
                      (col("Shelf", "days_left"), "Days left"), (col("Shelf", "promos_90d"), "Promos (90d)")]},
          heading="On promo now (deepest first)", sort=(col("Shelf", "discount_pct"), "Descending"),
          filters=[in_filter("promo_now_b", "Shelf", "on_promo", ["Yes"])],
          objects=colour_cols(("Shelf.name", "Shelf Ours Colour", "fontColor")))
    p.add("tableEx", 420, 464, 850, 246,
          {"Values": [(col("Promotions", "start_date"), "Started"), (col("Promotions", "ended_on"), "Ended"),
                      (col("Products", "name"), "Product"), (col("Promotions", "days_on_promo"), "Days"),
                      (col("Promotions", "max_discount_pct"), "Max discount %"), (col("Promotions", "offer_label"), "Offer / campaign"),
                      (col("Promotions", "started_before_tracking"), "Started before tracking")]},
          heading="Every promo episode (newest first)", sort=(col("Promotions", "start_date"), "Descending"))

    # ---------- C. offers and multi-buys ----------
    p = Page("retailoffers", "Offers & multi-buys", sites); pages.append(p)
    p.header("Offers & multi-buys: campaigns, featured sections and pack deals",
             "Campaign / offer section and end date as the website shows them; pack deals (Buy 2 get 1, +50% extra, bundles) read from product names")
    pickers(p, (col("PackOffers", "pack_offer_type"), "Pack offer type"))
    for i, (m, label) in enumerate([("Shelf With Offer", "Products in a campaign / section"),
                                    ("Shelf Ending In 7 Days", "Offers ending in 7 days"),
                                    ("Pack Offers Listed", "Pack deals listed now"), ("Pack Offers Gone", "Pack deals gone")]):
        p.card(10 + i * 318, 124, 308, 84, m, label)
    p.add("barChart", 10, 216, 400, 240,
          {"Category": [(col("Shelf", "offer_label"), "Campaign / section")], "Y": [(meas("Shelf With Offer"), "Products")]},
          heading="Campaigns and featured sections running now", sort=(meas("Shelf With Offer"), "Descending"))
    p.add("barChart", 10, 464, 400, 246,
          {"Category": [(col("PackOffers", "pack_offer_type"), "Pack deal")], "Y": [(meas("Pack Offers Listed"), "Listed now")]},
          heading="Pack deals listed now, by type", sort=(meas("Pack Offers Listed"), "Descending"))
    p.add("tableEx", 420, 216, 850, 240,
          {"Values": [(col("Shelf", "offer_label"), "Campaign / section"), (col("Shelf", "name"), "Product"),
                      (col("Shelf", "price_paid"), "Price paid"), (col("Shelf", "discount_pct"), "Promo %"),
                      (col("Shelf", "offer_ends"), "Ends"), (col("Shelf", "days_left"), "Days left")]},
          heading="Products in a campaign or offer section (ending soonest first)",
          sort=(col("Shelf", "days_left"), "Ascending"),
          filters=[not_blank_filter("offer_only_c", "Shelf", "offer_label")],
          objects=colour_cols(("Shelf.name", "Shelf Ours Colour", "fontColor")))
    p.add("tableEx", 420, 464, 850, 246,
          {"Values": [(col("PackOffers", "pack_offer_type"), "Pack deal"), (col("PackOffers", "name"), "Product"),
                      (col("PackOffers", "first_seen"), "First seen"), (col("PackOffers", "last_seen"), "Last seen"),
                      (col("PackOffers", "listed_now"), "Listed now")]},
          heading="Pack deals: when they appeared and left (newest first)",
          sort=(col("PackOffers", "first_seen"), "Descending"))

    # ---------- D. any website product: its full record ----------
    p = Page("product", "Product detail", sites); pages.append(p)
    p.header("Product detail: one product's full record",
             "Pick a retailer and a product (any product on their website, not only ours)")
    p.slicer(10, 60, 330, 56, col("Products", "competitor"), "Retailer (one at a time)", buttons=True, single=True)
    p.slicer(350, 60, 300, 56, CAT_TREE, "Their category")
    p.slicer(660, 60, 380, 56, col("Products", "name"), "Product (type to search, pick one)", single=True)
    p.slicer(1050, 60, 220, 56, col("Date", "Date"), "Dates", mode="Between")
    for i, (m, label) in enumerate([("Shelf Price Paid", "Price paid now (KES)"), ("Shelf Normal Price", "Normal price (KES)"),
                                    ("Shelf Place In Category", "Place in its category"), ("Times On Promo", "Times on promo (tracked)"),
                                    ("Shelf Promo Days 90d", "Days on promo (90 days)"), ("Avg Promo Discount %", "Average promo discount")]):
        p.card(10 + i * 212, 124, 202, 84, m, label)
    p.add("lineChart", 10, 216, 1260, 230,
          {"Category": [col("Date", "Date")],
           "Y": [(meas("Normal Price On Date"), "Normal price"), (meas("Price Paid On Date"), "Price paid (incl. promos)")]},
          heading="Price history")
    p.add("tableEx", 10, 454, 500, 256,
          {"Values": [(col("Promotions", "promo_period"), "Period"), (col("Promotions", "days_on_promo"), "Days"),
                      (col("Promotions", "max_discount_pct"), "Max discount %"), (col("Promotions", "offer_label"), "Offer / campaign"),
                      (col("Promotions", "ongoing"), "Running")]},
          heading="Promotions", sort=(col("Promotions", "promo_period"), "Descending"))
    p.add("tableEx", 520, 454, 380, 256,
          {"Values": [(col("PriceChanges", "date"), "Date"), (col("PriceChanges", "change_label"), "Change"),
                      (col("PriceChanges", "from_price"), "From"), (col("PriceChanges", "to_price"), "To"),
                      (col("PriceChanges", "change_pct"), "%")]},
          heading="Price changes", sort=(col("PriceChanges", "date"), "Descending"))
    p.add("tableEx", 910, 454, 360, 256,
          {"Values": [(col("OfferHistory", "observed_at"), "Seen"), (col("OfferHistory", "offer_label"), "Offer / campaign"),
                      (col("OfferHistory", "offer_to"), "Planned end"), (col("OfferHistory", "offer_ended"), "Ended")]},
          heading="Offer details over time", sort=(col("OfferHistory", "observed_at"), "Descending"))
    return pages


def colour_by(measure_name, colour_measure, prop="backColor"):
    """Conditional formatting of one value column from a measure that returns a colour (or blank)."""
    return {"values": [{"properties": {prop: {"solid": {"color": {"expr": meas(colour_measure)}}}},
                        "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}],
                                     "metadata": f"Metrics.{measure_name}"}}]}


def build_pages() -> list[Page]:
    pages = []
    R = 1270   # right edge

    # ================= 1. ACTION LIST: what changed or is out of line, ranked =================
    p = Page("actions", "Action list"); pages.append(p)
    p.header("What needs action", "Healthy U items vs rivals at Foodplus, Naivas and Quickmart · rebuilt after every daily crawl")
    p.slicer(10, 60, 420, 56, col("Actions", "retailer"), "Retailer", buttons=True)
    p.slicer(440, 60, 300, 56, col("Actions", "priority_label"), "Priority", buttons=True)
    p.slicer(750, 60, 260, 56, col("Actions", "action_type"), "Type of action")
    p.slicer(1020, 60, 250, 56, col("Actions", "category"), "Category")
    for i, (m, label) in enumerate([("Act Now", "Act now"), ("This Week", "Look at this week"),
                                    ("Retailer Gaps", "Our price differs by retailer"), ("Rival Promos New", "New rival promos"),
                                    ("Our Price Moves", "Our price changed"), ("Rival Price Moves", "Rival price changed")]):
        p.card(10 + i * 212, 124, 202, 84, m, label)
    p.add("tableEx", 10, 216, 1260, 494,
          {"Values": [(col("Actions", "priority_label"), "Priority"), (col("Actions", "action_type"), "What"),
                      (col("Actions", "retailer"), "Retailer"), (col("Actions", "headline"), "Headline"),
                      (col("Actions", "detail"), "Detail")]},
          heading="Ranked list: start at the top",
          sort=(col("Actions", "priority_label"), "Ascending"))

    # ================= 2. OUR PRICES BY RETAILER: same item, side by side =================
    p = Page("ourprices", "Our prices by retailer", [ours_filter("ours_p2")]); pages.append(p)
    p.header("Our items on the shelf today", "Red = dearest retailer, green = cheapest (when they differ by 5%+) · ▲▼ = normal price vs 7 days ago")
    p.slicer(10, 60, 420, 56, col("ItemPrices", "retailer"), "Retailer", buttons=True)
    p.slicer(440, 60, 300, 56, [col("Items", "category_1"), col("Items", "category_2"), col("Items", "category_3")], "Category")
    p.slicer(750, 60, 240, 56, col("Items", "brand"), "Brand")
    p.slicer(1000, 60, 270, 56, col("Items", "uniform_name"), "Item (type to search)")
    for i, (m, label) in enumerate([("Items Online", "Our items found online"), ("Items At 2+ Retailers", "Sold at 2+ retailers"),
                                    ("Items With Retailer Gap", "Price differs 5%+"), ("Listings On Promo Now", "Our listings on promo"),
                                    ("Out Of Stock Listings", "Out of stock online"), ("Items To Check", "Matches to check")]):
        p.card(10 + i * 212, 124, 202, 84, m, label)
    p.add("pivotTable", 10, 216, 1260, 494,
          {"Rows": [(col("Items", "uniform_name"), "Item")], "Columns": [(col("ItemPrices", "retailer"), "Retailer")],
           "Values": [(meas("Shelf Price"), "Price paid"), (meas("Shelf Signal"), "Move / promo"),
                      (meas("Gap Between Retailers %"), "Gap")]},
          heading="Price paid today: one row per item, one column per retailer",
          sort=(col("Items", "uniform_name"), "Ascending"),
          objects=colour_by("Shelf Price", "Shelf Price Colour"))

    # ================= 3. PRICE VS RIVALS: per kg / litre / piece, similar pack sizes =================
    p = Page("rivals", "Price vs rivals"); pages.append(p)
    p.header("Where we sit against rivals", "Per kg / litre / piece, same retailer, same category, pack size between half and double ours")
    p.slicer(10, 60, 420, 56, col("Position", "retailer"), "Retailer", buttons=True)
    p.slicer(440, 60, 300, 56, col("Position", "compare_group"), "Category")
    p.slicer(750, 60, 240, 56, col("Items", "brand"), "Brand")
    p.slicer(1000, 60, 270, 56, col("Items", "uniform_name"), "Item (type to search)")
    for i, (m, label) in enumerate([("Items Compared", "Items with rivals"), ("Items Above Typical Rival", "Dearer than typical rival"),
                                    ("Items Below Typical Rival", "Cheaper than typical rival"),
                                    ("Avg Gap Vs Typical %", "Average gap vs typical")]):
        p.card(10 + i * 318, 124, 308, 84, m, label)
    p.add("barChart", 10, 216, 400, 494,
          {"Category": [(col("Position", "compare_group"), "Category")], "Y": [(meas("Avg Gap Vs Typical %"), "Gap vs typical rival")]},
          heading="Our premium vs the typical rival, by category",
          sort=(meas("Avg Gap Vs Typical %"), "Descending"))
    p.add("tableEx", 420, 216, 850, 494,
          {"Values": [(col("Items", "uniform_name"), "Our item"), (col("Position", "retailer"), "Retailer"),
                      (col("Position", "our_price"), "Our price"), (col("Position", "our_per_unit"), "Ours per unit"),
                      (col("Position", "unit_label"), "Unit"), (col("Position", "rival_median_per_unit"), "Typical rival"),
                      (col("Position", "gap_vs_median_pct"), "Gap vs typical %"), (col("Position", "rival_name"), "Cheapest rival"),
                      (col("Position", "rival_supplier"), "Their supplier"), (col("Position", "rival_per_unit"), "Cheapest per unit"),
                      (col("Position", "cheaper_rivals"), "Rivals cheaper"), (col("Position", "rivals"), "Rivals")]},
          heading="Each of our items vs similar rivals", sort=(col("Position", "gap_vs_median_pct"), "Descending"))

    # ================= 4. PROMO PRESSURE: who is discounting in our categories =================
    p = Page("pressure", "Promo pressure",
             [in_filter("scope_p4", "ItemPrices", "scope", ["Ours", "Rival in our categories"])]); pages.append(p)
    p.header("Who is discounting in our categories", "Promos running today, in categories where we're listed at the same retailer")
    p.slicer(10, 60, 420, 56, col("ItemPrices", "retailer"), "Retailer", buttons=True)
    p.slicer(440, 60, 300, 56, col("ItemPrices", "compare_group"), "Category")
    p.slicer(750, 60, 240, 56, col("ItemPrices", "scope"), "Ours / rival", buttons=True)
    p.slicer(1000, 60, 270, 56, col("Items", "supplier_group"), "Supplier")
    for i, (m, label) in enumerate([("Our Share On Promo %", "Our listings on promo"), ("Rival Share On Promo %", "Rival listings on promo"),
                                    ("Rival Listings On Promo", "Rival promos running"), ("Deepest Rival Discount %", "Deepest rival discount")]):
        p.card(10 + i * 318, 124, 308, 84, m, label)
    p.add("barChart", 10, 216, 400, 494,
          {"Category": [(col("Items", "supplier_group"), "Supplier")], "Y": [(meas("Rival Listings On Promo"), "Listings on promo")]},
          heading="Rival promos running now, by supplier", sort=(meas("Rival Listings On Promo"), "Descending"))
    p.add("tableEx", 420, 216, 850, 494,
          {"Values": [(col("ItemPrices", "retailer"), "Retailer"), (col("Items", "supplier_group"), "Supplier"),
                      (col("Items", "uniform_name"), "Item"), (col("ItemPrices", "compare_group"), "Category"),
                      (col("ItemPrices", "normal_price"), "Normal"), (col("ItemPrices", "promo_price"), "Promo"),
                      (col("ItemPrices", "discount_pct"), "Discount %"), (col("ItemPrices", "scope"), "Ours / rival")]},
          heading="Promos running today (ours and rivals in our categories)",
          sort=(col("ItemPrices", "discount_pct"), "Descending"),
          filters=[cmp_filter("promo_only", "ItemPrices", "discount_pct", 1, "0D")])

    # ================= 5. ITEM DETAIL: one item's history at every retailer =================
    p = Page("detail", "Item detail"); pages.append(p)
    p.header("One item, every retailer", "Pick an item: its price history, where it's listed, its changes and promos")
    p.slicer(10, 60, 560, 56, col("Items", "uniform_name"), "Item (type to search, pick one)")
    p.slicer(580, 60, 200, 56, col("Items", "ours"), "Ours / rival", buttons=True)
    p.slicer(790, 60, 240, 56, col("Products", "competitor"), "Retailer", buttons=True)
    p.slicer(1040, 60, 230, 56, col("Date", "Date"), "Dates", mode="Between")
    p.add("lineChart", 10, 124, 1260, 240,
          {"Category": [col("Date", "Date")], "Y": [(meas("Price Paid On Date"), "Price paid (incl. promos)")],
           "Series": [(col("Products", "competitor"), "Retailer")]},
          heading="Price paid per retailer")
    p.add("tableEx", 10, 372, 1260, 140,
          {"Values": [(col("Products", "competitor"), "Retailer"), (col("Products", "retailer_code"), "Their code"),
                      (col("Products", "name"), "Name on website"), (meas("Latest Normal Price"), "Normal price"),
                      (meas("Latest Promo Price"), "Promo price"), (col("Products", "link_method"), "Matched by"),
                      (col("Products", "url"), "Link")]},
          heading="Where it is listed")
    p.add("tableEx", 10, 520, 680, 190,
          {"Values": [(col("PriceChanges", "date"), "Date"), (col("Products", "competitor"), "Retailer"),
                      (col("PriceChanges", "change_label"), "Change"), (col("PriceChanges", "from_price"), "From"),
                      (col("PriceChanges", "to_price"), "To"), (col("PriceChanges", "change_pct"), "Change %")]},
          heading="Price changes", sort=(col("PriceChanges", "date"), "Descending"))
    p.add("tableEx", 700, 520, 570, 190,
          {"Values": [(col("Products", "competitor"), "Retailer"), (col("Promotions", "promo_period"), "Period"),
                      (col("Promotions", "days_on_promo"), "Days"), (col("Promotions", "max_discount_pct"), "Max discount %"),
                      (col("Promotions", "ongoing"), "Running")]},
          heading="Promotions", sort=(col("Promotions", "promo_period"), "Descending"))

    # ================= 6. HISTORY: all changes and promo episodes =================
    p = Page("alerts", "Price changes"); pages.append(p)
    p.header("Every price change", "Normal price up / down, promos started, changed and ended")
    p.slicer(10, 60, 420, 56, col("Products", "competitor"), "Retailer", buttons=True)
    p.slicer(440, 60, 200, 56, col("Items", "ours"), "Ours / rival", buttons=True)
    p.slicer(650, 60, 300, 56, [col("Items", "category_1"), col("Items", "category_2"), col("Items", "category_3")], "Category")
    p.slicer(960, 60, 310, 56, col("Items", "supplier_group"), "Supplier")
    for i, (m, label) in enumerate([("Normal Price Increases", "Normal price increases"), ("Normal Price Drops", "Normal price drops"),
                                    ("Promos Started", "Promos started"), ("Promos Ended", "Promos ended")]):
        p.card(10 + i * 318, 124, 308, 84, m, label)
    p.add("tableEx", 10, 216, 820, 494,
          {"Values": [(col("PriceChanges", "date"), "Date"), (col("Products", "competitor"), "Retailer"),
                      (col("Items", "uniform_name"), "Item"), (col("Items", "supplier_group"), "Supplier"),
                      (col("PriceChanges", "change_label"), "Change"), (col("PriceChanges", "from_price"), "From"),
                      (col("PriceChanges", "to_price"), "To"), (col("PriceChanges", "change_pct"), "Change %")]},
          heading="Price changes", sort=(col("PriceChanges", "date"), "Descending"))
    p.add("columnChart", 840, 216, 430, 494,
          {"Category": [col("Date", "Date")], "Y": [(meas("All Price Changes"), "Changes")],
           "Series": [(col("PriceChanges", "change_label"), "Change")]},
          heading="Changes per day")

    p = Page("promos", "Promo history"); pages.append(p)
    p.header("Promo episodes", "How often, how long and how deep: ours and rivals")
    p.slicer(10, 60, 420, 56, col("Products", "competitor"), "Retailer", buttons=True)
    p.slicer(440, 60, 200, 56, col("Items", "ours"), "Ours / rival", buttons=True)
    p.slicer(650, 60, 300, 56, [col("Items", "category_1"), col("Items", "category_2"), col("Items", "category_3")], "Category")
    p.slicer(960, 60, 310, 56, col("Items", "supplier_group"), "Supplier")
    for i, (m, label) in enumerate([("Times On Promo", "Promo episodes"), ("Promos Running Now", "Running now"),
                                    ("Avg Promo Length (days)", "Average length (days)"), ("Avg Promo Discount %", "Average discount")]):
        p.card(10 + i * 318, 124, 308, 84, m, label)
    p.add("tableEx", 10, 216, 820, 494,
          {"Values": [(col("Promotions", "start_date"), "Started"), (col("Products", "competitor"), "Retailer"),
                      (col("Items", "uniform_name"), "Item"), (col("Items", "supplier_group"), "Supplier"),
                      (col("Promotions", "promo_period"), "Period"), (col("Promotions", "days_on_promo"), "Days"),
                      (col("Promotions", "max_discount_pct"), "Max discount %"), (col("Promotions", "ongoing"), "Running")]},
          heading="Promo episodes", sort=(col("Promotions", "start_date"), "Descending"))
    p.add("columnChart", 840, 216, 430, 240,
          {"Category": [(col("Promotions", "start_weekday"), "Weekday")], "Y": [(meas("Times On Promo"), "Promos")],
           "Series": [(col("Products", "competitor"), "Retailer")]},
          heading="Which weekday do promos start?")
    p.add("columnChart", 840, 464, 430, 246,
          {"Category": [(col("Promotions", "discount_band"), "Discount")], "Y": [(meas("Times On Promo"), "Promos")],
           "Series": [(col("Products", "competitor"), "Retailer")]},
          heading="How deep are the discounts?")

    # ================= 7. MATCHING: file items not yet found on the websites =================
    p = Page("matching", "Matching to check"); pages.append(p)
    p.header("Items not matched to a website yet", "Confirm the right one in config/confirmed_matches.csv (retailer, retailer_code, web_sku; web_sku = none if not sold online)")
    p.slicer(10, 60, 420, 56, col("MatchReview", "retailer"), "Retailer", buttons=True)
    p.slicer(440, 60, 200, 56, col("Items", "ours"), "Ours / rival", buttons=True)
    p.slicer(650, 60, 360, 56, col("MatchReview", "uniform_name"), "Item (type to search)")
    p.card(1020, 60, 250, 56, "Items To Check", "Items to check")
    p.add("tableEx", 10, 124, 1260, 586,
          {"Values": [(col("MatchReview", "retailer"), "Retailer"), (col("MatchReview", "retailer_code"), "Their code"),
                      (col("MatchReview", "retailer_name"), "Name in their file"), (col("MatchReview", "rank"), "Option"),
                      (col("MatchReview", "web_name"), "Website product"), (col("MatchReview", "web_sku"), "web_sku"),
                      (col("MatchReview", "score"), "Match score"), (col("MatchReview", "web_url"), "Link")]},
          heading="Suggested website products", sort=(col("MatchReview", "retailer_code"), "Ascending"))

    # ================= 8+. WHOLE MARKET (everything online, including categories you don't sell) =================
    p = Page("overview", "Whole market"); pages.append(p)
    p.standard_slicers()
    for i, (m, label) in enumerate([("Products Tracked", "Products tracked"), ("Products On Promo Now", "On promo now"),
                                    ("Share On Promo %", "Share on promo"), ("Normal Price Increases", "Price increases"),
                                    ("Normal Price Drops", "Price drops"), ("Promos Started", "Promos started")]):
        p.card(10 + i * 210, 80, 200, 90, m, label)
    p.add("pivotTable", 10, 180, 760, 530,
          {"Rows": [col("Products", "site_category_1"), col("Products", "site_category_2"), col("Products", "site_category_3")],
           "Columns": [col("Products", "competitor")], "Values": [meas("Products Tracked")]},
          heading="Market map: products per category and competitor")
    p.add("tableEx", 780, 180, 490, 530,
          {"Values": [col("Products", "competitor"), col("Products", "name"), (meas("Latest Price Paid"), "Price paid"),
                      (meas("Promo Discount %"), "Promo %")]},
          heading="Price ladder (pick a category)", sort=(meas("Latest Price Paid"), "Ascending"))

    p = Page("latest", "All website prices"); pages.append(p)
    p.standard_slicers()
    p.add("tableEx", 10, 80, 1260, 630,
          {"Values": [col("Products", "competitor"), col("Products", "site_category"), col("Products", "name"),
                      (meas("Latest Normal Price"), "Normal price"), (meas("Latest Promo Price"), "Promo price"),
                      (meas("Promo Discount %"), "Promo %"), (meas("Latest Price Paid"), "Price paid"), col("Products", "url")]},
          heading="Latest prices", sort=(col("Products", "name"), "Ascending"))

    p = Page("health", "Scraper health"); pages.append(p)
    p.card(10, 10, 250, 90, "Failed Runs", "Failed or partial runs")
    p.card(270, 10, 250, 90, "Delisted Products", "Delisted products")
    p.card(530, 10, 250, 90, "Last Run", "Last run")
    p.add("tableEx", 10, 110, 1260, 600,
          {"Values": [col("ScraperRuns", "started_at"), col("ScraperRuns", "competitor"), col("ScraperRuns", "status"),
                      col("ScraperRuns", "items_seen"), col("ScraperRuns", "items_changed"), col("ScraperRuns", "error")]},
          heading="Scraper runs", sort=(col("ScraperRuns", "started_at"), "Descending"))
    # per-retailer pages (whole website, each retailer's own categories) right after the action list
    return [pages[0]] + retailer_pages() + pages[1:]


def build_report(pages):
    d = REPORT / "definition"
    write_json(REPORT / ".platform", platform("Report", "PriceWatch"))
    write_json(REPORT / "definition.pbir", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0", "datasetReference": {"byPath": {"path": "../PriceWatch.SemanticModel"}}})
    write_json(d / "version.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
        "version": "2.0.0"})
    write_json(d / "report.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/1.3.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.61", "type": "SharedResources"},
                            "customTheme": {"name": "PriceWatch.json", "reportVersionAtImport": "5.61", "type": "RegisteredResources"}},
        "layoutOptimization": "None",
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources",
                              "items": [{"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]},
                             {"name": "RegisteredResources", "type": "RegisteredResources",
                              "items": [{"name": "PriceWatch.json", "path": "PriceWatch.json", "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True}})
    theme = HERE / "theme" / "CY24SU10.json"
    dest = REPORT / "StaticResources" / "SharedResources" / "BaseThemes" / "CY24SU10.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(theme, dest)
    custom = REPORT / "StaticResources" / "RegisteredResources" / "PriceWatch.json"
    custom.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "theme" / "PriceWatch.json", custom)
    write_json(d / "pages" / "pages.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p.id for p in pages], "activePageName": pages[0].id})
    for p in pages:
        page = {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/1.4.0/schema.json",
                "name": p.id, "displayName": p.name, "displayOption": "FitToPage", "height": 720, "width": 1280}
        if p.filters:
            page["filterConfig"] = {"filters": p.filters}
        write_json(d / "pages" / p.id / "page.json", page)
        for v in p.visuals:
            write_json(d / "pages" / p.id / "visuals" / v["name"] / "visual.json", v)


def main():
    if OUT.exists():
        # rebuild everything EXCEPT Power BI's local data cache and settings (the .pbi folders), so the
        # report still has its data when reopened (an empty model also trips a Power BI Desktop bug:
        # "Object reference not set" from its missing-data warning)
        def clear(folder: Path):
            for child in folder.iterdir():
                if child.name == ".pbi":
                    continue
                if child.is_dir():
                    clear(child)
                    if not any(child.iterdir()):
                        child.rmdir()
                else:
                    child.unlink()
        clear(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    measures = build_model()
    pages = build_pages()
    build_report(pages)
    write_json(OUT / "PriceWatch.pbip", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": "PriceWatch.Report"}}],
        "settings": {"enableAutoRecovery": True}})
    print(f"Built {OUT}: {len(TABLES) + 2} tables, {len(RELATIONSHIPS)} relationships, {len(measures)} measures, "
          f"{len(pages)} pages, {sum(len(p.visuals) for p in pages)} visuals")


if __name__ == "__main__":
    main()
