SELECT
    orders.id AS order_id,
    orders.ordered_on AS day,
    stores.name AS store,
    orders.payment,
    SUM(order_items.quantity * order_items.unit_price) AS amount
FROM orders
JOIN stores ON stores.id = orders.store_id
JOIN order_items ON order_items.order_id = orders.id
WHERE orders.status = 'refunded'
    AND orders.ordered_on BETWEEN :month_start AND :month_end
GROUP BY orders.id
ORDER BY orders.ordered_on, orders.id;
