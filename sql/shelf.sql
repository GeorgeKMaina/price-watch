-- Today's shelf at each retailer (table shelf_now, read by Power BI as v_shelf).
-- Run by `python -m pricewatch.refresh` after each crawl, in one transaction.
-- One row per product listed in the last 3 days, in the retailer's OWN category tree, with:
--   price paid now, discount, price per kg / litre / piece (pack size read from the name),
--   its rank in its category (1 = cheapest) and Cheapest / Dearest flags,
--   offer label and days left, pack offer type ("Buy X get Y free" ...),
--   the running promo's start, and its promo record over the last 90 days.

DELETE FROM shelf_now;

INSERT INTO shelf_now
WITH s AS (SELECT timezone, (now() AT TIME ZONE timezone)::date AS today FROM report_settings),
cur AS (
    SELECT p.id AS product_id, p.competitor AS retailer, p.name, p.url, p.site_category,
           NULLIF(split_part(p.site_category, ' > ', 1), '') AS cat_1,
           NULLIF(split_part(p.site_category, ' > ', 2), '') AS cat_2,
           NULLIF(split_part(p.site_category, ' > ', 3), '') AS cat_3,
           NULLIF(split_part(p.site_category, ' > ', 4), '') AS cat_4,
           lp.normal_price, lp.promo_price, lp.in_stock,
           ago.normal_price AS normal_30d_ago
    FROM products p CROSS JOIN s
    CROSS JOIN LATERAL (SELECT x.normal_price, x.promo_price, x.in_stock FROM prices x
                        WHERE x.product_id = p.id ORDER BY x.observed_at DESC, x.id DESC LIMIT 1) lp
    LEFT JOIN LATERAL (SELECT x.normal_price FROM prices x
                       WHERE x.product_id = p.id
                         AND x.observed_at < ((s.today - 29)::timestamp AT TIME ZONE s.timezone)
                       ORDER BY x.observed_at DESC, x.id DESC LIMIT 1) ago ON true
    WHERE p.last_seen > now() - interval '3 days' AND p.competitor NOT LIKE '%(old)%'
),
promo AS (   -- promo record of the products on the shelf
    SELECT pr.product_id,
           MAX(pr.start_date) FILTER (WHERE pr.ongoing = 'Yes')                       AS promo_since,
           MAX(pr.days_on_promo) FILTER (WHERE pr.ongoing = 'Yes')                    AS promo_days_so_far,
           COUNT(*) FILTER (WHERE pr.last_promo_date >= s.today - 89)                 AS promos_90d,
           SUM(GREATEST(0, LEAST(pr.last_promo_date, s.today)
                           - GREATEST(pr.start_date, s.today - 89) + 1))              AS promo_days_90d,
           MAX(pr.ended_on - 1) FILTER (WHERE pr.ongoing = 'No')                      AS last_promo_ended
    FROM v_promotions pr CROSS JOIN s
    WHERE pr.product_id IN (SELECT product_id FROM cur)
    GROUP BY pr.product_id
),
b AS (
    SELECT c.*,
           COALESCE(c.promo_price, c.normal_price)                                    AS price_paid,
           z.pack_size, z.pack_unit,
           CASE WHEN z.pack_size > 0 THEN round(COALESCE(c.promo_price, c.normal_price) / z.pack_size
                    * CASE WHEN z.pack_unit IN ('g', 'ml') THEN 1000 ELSE 1 END, 1) END AS per_unit,
           CASE z.pack_unit WHEN 'g' THEN 'per kg' WHEN 'ml' THEN 'per litre' WHEN 'pc' THEN 'per piece' END AS unit_label,
           o.offer_label,
           (o.offer_to AT TIME ZONE 'Africa/Nairobi')::date                           AS offer_ends,
           o.days_left,
           pk.pack_offer_type,
           pm.promo_since, pm.promo_days_so_far, COALESCE(pm.promos_90d, 0) AS promos_90d,
           COALESCE(pm.promo_days_90d, 0) AS promo_days_90d, pm.last_promo_ended,
           CASE WHEN i.ours THEN 'Ours' WHEN i.item_key IS NOT NULL THEN 'Rival (in our files)' ELSE 'Other' END AS ours,
           i.supplier_group AS supplier
    FROM cur c
    LEFT JOIN product_sizes z ON z.product_id = c.product_id
    LEFT JOIN v_offers o ON o.product_id = c.product_id
    LEFT JOIN v_pack_offers pk ON pk.product_id = c.product_id
    LEFT JOIN promo pm ON pm.product_id = c.product_id
    LEFT JOIN product_links l ON l.product_id = c.product_id
    LEFT JOIN items i ON i.item_key = l.item_key
),
r AS (
    SELECT b.*,
           COUNT(*) OVER w                                                            AS products_in_category,
           RANK() OVER (w ORDER BY b.price_paid)                                      AS price_rank,
           MAX(b.price_paid) OVER w                                                   AS cat_max,
           MIN(b.price_paid) OVER w                                                   AS cat_min,
           CASE WHEN b.per_unit IS NOT NULL THEN RANK() OVER (
                PARTITION BY b.retailer, b.site_category, b.unit_label, (b.per_unit IS NULL) ORDER BY b.per_unit) END AS per_unit_rank,
           COUNT(b.per_unit) OVER (PARTITION BY b.retailer, b.site_category, b.unit_label) AS per_unit_count,
           MAX(b.per_unit) OVER (PARTITION BY b.retailer, b.site_category, b.unit_label) AS pu_max
    FROM b
    WINDOW w AS (PARTITION BY b.retailer, b.site_category)
)
SELECT product_id, retailer, cat_1, cat_2, cat_3, cat_4, site_category, name, url,
       normal_price, promo_price, price_paid,
       CASE WHEN promo_price IS NOT NULL THEN round((normal_price - promo_price) * 100 / NULLIF(normal_price, 0), 1) END,
       CASE WHEN promo_price IS NOT NULL THEN 'Yes' ELSE 'No' END,
       CASE WHEN in_stock IS NULL THEN NULL WHEN in_stock THEN 'Yes' ELSE 'No' END,
       pack_size, pack_unit, per_unit, unit_label,
       offer_label, offer_ends, days_left, pack_offer_type,
       promo_since, promo_days_so_far, promos_90d, promo_days_90d, last_promo_ended,
       normal_30d_ago,
       CASE WHEN normal_30d_ago > 0 AND normal_30d_ago <> normal_price
            THEN round((normal_price - normal_30d_ago) * 100 / normal_30d_ago, 1) END,
       ours, supplier,
       products_in_category, price_rank,
       CASE WHEN products_in_category < 2 OR cat_max = cat_min THEN NULL
            WHEN price_paid = cat_min THEN 'Cheapest'
            WHEN price_paid = cat_max THEN 'Dearest' END,
       per_unit_rank,
       CASE WHEN per_unit IS NULL OR per_unit_count < 2 THEN NULL
            WHEN per_unit_rank = 1 THEN 'Cheapest ' || unit_label
            WHEN per_unit = pu_max THEN 'Dearest ' || unit_label END
FROM r;
