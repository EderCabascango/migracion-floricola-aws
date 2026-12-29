-- ¿Qué clientes están bajando? (los que más dinero dejaron de comprar, primero)
select c.nombre as cliente, c.pais, r.monto_anterior, r.monto_actual, r.variacion_pct, r.ultima_compra
from resumen_clientes r
join dim_cliente c on c.cliente_id = r.cliente_id
where r.estado = 'baja'
order by r.monto_actual - r.monto_anterior
