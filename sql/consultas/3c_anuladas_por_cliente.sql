-- ¿Cuántas facturas se anularon y de qué cliente? (no cuentan como venta)
select c.nombre as cliente, count(distinct a.factura_id) as facturas_anuladas, round(sum(a.monto), 2) as monto_anulado
from fact_anuladas a
join dim_cliente c on c.cliente_id = a.cliente_id
group by c.nombre
order by facturas_anuladas desc, monto_anulado desc
limit 10
