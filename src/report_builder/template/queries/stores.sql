-- Sales by store for the month, against each store's target.
SELECT
    stores.name AS store,
    stores.city,
    COUNT(DISTINCT orders.id) AS orders,
    COALESCE(SUM(order_items.quantity * order_items.unit_price), 0) AS sales,
    stores.monthly_target AS target,
    COALESCE(SUM(order_items.quantity * order_items.unit_price), 0) * 1.0
        / stores.monthly_target AS vs_target
FROM stores
-- LEFT JOIN keeps a store that sold nothing, which is worth seeing.
LEFT JOIN orders
    ON orders.store_id = stores.id
    AND orders.status = 'paid'
    AND orders.ordered_on BETWEEN :month_start AND :month_end
LEFT JOIN order_items ON order_items.order_id = orders.id
GROUP BY stores.id
ORDER BY sales DESC;
