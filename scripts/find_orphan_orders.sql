-- Review orders that have no rows in order_items.
-- Read-only query: does NOT delete or modify any data.

SELECT
    o.id AS order_id,
    o.user_id,
    o.restaurant_id,
    o.status,
    o.total,
    o.eta_minutes,
    o.delivery_address,
    o.details
FROM orders AS o
LEFT JOIN order_items AS oi
    ON oi.order_id = o.id
WHERE oi.id IS NULL
ORDER BY o.id;
