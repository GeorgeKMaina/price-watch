# Sending Price Watch to Databricks

Each scraper run uploads one file to a Databricks volume: every product with its normal price, promo price,
stock, category and offer details, plus a small `.run.json` with the run's status. A Databricks notebook in the
nightly job turns the files into the price history, promotions, offers and pack offers.

The scrapers stay where they run today: Foodplus and Naivas on GitHub Actions, Quickmart on the office PC
(Quickmart blocks cloud servers), Carrefour from saved pages. Only the destination changes.

While both are set up, runs save to **Supabase and Databricks side by side**. When Databricks has been
checked for about a week, remove the `DATABASE_URL` secret and Supabase is no longer used.

## 1. Create the upload folder (once, in Databricks)

Run in a notebook or the SQL editor:

```sql
CREATE VOLUME IF NOT EXISTS hu_dw_dev.control.pricewatch_inbox
COMMENT 'Price Watch scraper files (GitHub Actions and the office PC upload here)';
```

It is a volume of its own, so the uploader can be allowed to write here and nowhere else.

## 2. Create the uploader's login

**Recommended: a service principal** (needs a workspace admin):

1. Databricks: **Settings → Identity and access → Service principals → Add service principal → Add new**,
   name it `pricewatch-uploader`.
2. Open it → **Secrets → Generate secret**. Copy the **Client ID** and the **Secret** (shown once).
3. Give it access to the upload volume only (replace `<client-id>` with the Client ID):

```sql
GRANT USE CATALOG ON CATALOG hu_dw_dev TO `<client-id>`;
GRANT USE SCHEMA ON SCHEMA hu_dw_dev.control TO `<client-id>`;
GRANT READ VOLUME, WRITE VOLUME ON VOLUME hu_dw_dev.control.pricewatch_inbox TO `<client-id>`;
```

**Stop-gap if no admin is available: a personal access token.** **Settings → Developer → Access tokens →
Generate new token** (comment `pricewatch`, lifetime 90 days). It can do everything you can do, so replace it
with a service principal as soon as possible, and never share it.

## 3. Add the settings to GitHub

Repository → **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Value |
|---|---|
| `DATABRICKS_HOST` | `https://dbc-121f8746-d10d.cloud.databricks.com` |
| `DATABRICKS_CLIENT_ID` | the service principal's Client ID |
| `DATABRICKS_CLIENT_SECRET` | its Secret |

(Or `DATABRICKS_TOKEN` = the personal access token, instead of the two client lines.)

## 4. Add the same settings on the office PC (Quickmart)

Open the `.env` file in the project folder (next to the existing `DATABASE_URL` line) and add:

```
DATABRICKS_HOST=https://dbc-121f8746-d10d.cloud.databricks.com
DATABRICKS_CLIENT_ID=...
DATABRICKS_CLIENT_SECRET=...
```

`.env` is never committed (it is in `.gitignore`).

So the Quickmart crawl runs without anyone logged in: Task Scheduler → task **PriceWatch Quickmart** →
Properties → **Run whether user is logged on or not**, and on the Conditions tab tick
**Wake the computer to run this task**. Set the PC never to sleep while plugged in.

## 5. Test

On the office PC:

```
python -m pricewatch.run --only naivas --max-categories 2
```

It should print `Saving to: Supabase + Databricks` and `uploaded to Databricks: /Volumes/...`. In Databricks,
**Catalog → hu_dw_dev → control → pricewatch_inbox** shows the new files.

## 6. Copy the history (once)

On the office PC:

```
python -m pricewatch.export_all
```

Every Supabase table goes to `pricewatch_inbox/history/` (and to `exports/history/` on the PC as a backup).

## 7. After about a week side by side

1. Delete the `DATABASE_URL` secret on GitHub and the `DATABASE_URL` line in the PC's `.env`.
2. The `relabel` and `refresh` jobs in `.github/workflows/scrape.yml` and the `items`, `link`, `refresh` lines in
   `run_quickmart.bat` only work with Supabase. Their work moves to the Databricks notebook, so remove them then.
