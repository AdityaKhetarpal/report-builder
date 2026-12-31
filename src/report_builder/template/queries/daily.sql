SELECT
    orders.ordered_on AS day,
    COUNT(DISTINCT orders.id) AS orders,
    SUM(order_items.quantity * order_items.unit_price) AS sales
FROM orders
JOIN order_items ON order_items.order_id = orders.id
WHERE orders.status = 'paid'
    AND orders.ordered_on BETWEEN :month_start AND :month_end
GROUP BY orders.ordered_on
ORDER BY orders.ordered_on;
