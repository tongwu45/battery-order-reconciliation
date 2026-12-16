CREATE VIEW reconciliation AS
WITH receipts AS (
 SELECT w.po,w.line,w.sku,SUM(w.units) AS received,
 SUM(CASE WHEN w.day <= o.due THEN w.units ELSE 0 END) AS on_time_units
 FROM wms w JOIN orders o USING(po,line,sku) WHERE w.day <= :cutoff
 GROUP BY w.po,w.line,w.sku
), deliveries AS (
 SELECT po,line,sku,SUM(units) AS delivered FROM carrier WHERE day <= :cutoff GROUP BY po,line,sku
)
SELECT o.*,e.units AS edi_units,coalesce(w.received,0) AS received,coalesce(c.delivered,0) AS delivered,
 CASE WHEN e.units IS NULL THEN 'missing EDI' WHEN e.units <> o.ordered THEN 'EDI quantity mismatch' ELSE 'matched' END AS edi_status,
 CASE WHEN o.due > :cutoff THEN NULL WHEN coalesce(w.on_time_units,0)>=o.ordered THEN 1 ELSE 0 END AS on_time_in_full,
 coalesce(c.delivered,0)-coalesce(w.received,0) AS delivery_receipt_variance
FROM orders o LEFT JOIN edi e USING(po,line,sku) LEFT JOIN receipts w USING(po,line,sku) LEFT JOIN deliveries c USING(po,line,sku);
