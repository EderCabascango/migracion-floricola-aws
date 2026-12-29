-- ¿Cuántas facturas se anularon y de qué cliente? Mismo detalle que las ventas, pero NO es venta.
select
  l.id             as factura_linea_id,
  f.id             as factura_id,
  f.numero         as numero_factura,
  f.fecha,
  f.cliente_id,
  l.variedad_id,
  l.largo_cm,
  l.cantidad       as tallos,
  cast(l.precio_unitario as decimal(14,4)) as precio_tallo,
  cast(l.base as decimal(14,4))            as monto
from silver_factura_lineas l
join silver_facturas f on f.id = l.factura_id
where f.estado = 'anulada'
