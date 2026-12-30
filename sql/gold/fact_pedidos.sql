-- ¿Cuántos días pasan entre el pedido y el despacho, y cuántos pedidos se anulan? Una fila por pedido.
select
  id             as pedido_id,
  numero         as numero_pedido,
  cliente_id,
  fecha_pedido,
  fecha_despacho,
  -- un pedido anulado no se despachó: queda sin días y no entra en los promedios
  case when estado <> 'anulado' then datediff(fecha_despacho, fecha_pedido) end as dias_despacho,
  estado
from silver_pedidos
