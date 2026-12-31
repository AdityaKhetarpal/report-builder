-- The month's sales with no store join. The Stores sheet has to add up to this.
SELECT SUM(order_items.quantity * order_items.unit_price)
FROM order_items
WHERE order_items.order_id IN (
    SELECT id FROM orders
    WHERE status = 'paid' AND ordered_on BETWEEN :month_start AND :month_end
);
