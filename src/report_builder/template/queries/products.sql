SELECT
    products.name AS product,
    products.category,
    SUM(order_items.quantity) AS sold,
    SUM(order_items.quantity * order_items.unit_price) AS sales
FROM order_items
JOIN orders ON orders.id = order_items.order_id
JOIN products ON products.id = order_items.product_id
WHERE orders.status = 'paid'
    AND orders.ordered_on BETWEEN :month_start AND :month_end
GROUP BY products.id
ORDER BY sales DESC;
