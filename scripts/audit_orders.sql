-- Read-only audit of existing orders (does NOT modify or delete rows).
-- Flags: missing_items, duplicate_cart, ok.

WITH order_item_counts AS (
    SELECT
        order_id,
        COUNT(*) AS item_rows
    FROM order_items
    GROUP BY order_id
),
cart_order_counts AS (
    SELECT
        (details->>'cart_id') AS cart_id,
        COUNT(*) AS orders_for_cart
    FROM orders
    WHERE details->>'cart_id' IS NOT NULL
    GROUP BY details->>'cart_id'
)
SELECT
    o.id,
    (o.details->>'cart_id') AS cart_id,
    COALESCE(oic.item_rows, 0) AS item_rows,
    (o.confirmation_id IS NOT NULL) AS has_confirmation_id,
    o.total,
    CASE
        WHEN COALESCE(oic.item_rows, 0) = 0 THEN 'missing_items'
        WHEN COALESCE(coc.orders_for_cart, 0) > 1 THEN 'duplicate_cart'
        ELSE 'ok'
    END AS flag
FROM orders AS o
LEFT JOIN order_item_counts AS oic
    ON oic.order_id = o.id
LEFT JOIN cart_order_counts AS coc
    ON coc.cart_id = (o.details->>'cart_id')
ORDER BY o.id;
