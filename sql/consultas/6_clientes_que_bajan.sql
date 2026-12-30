-- ¿Qué clientes están bajando? Se mide en tallos (los que más tallos dejaron de comprar, primero)
select c.nombre as cliente, c.pais, r.tallos_anterior, r.tallos_actual, r.variacion_pct, r.ultima_compra,
       r.venta_finca_anterior as venta_a_precio_de_finca_anterior, r.venta_finca_actual as venta_a_precio_de_finca_actual
from resumen_clientes r
join dim_cliente c on c.cliente_id = r.cliente_id
where r.estado = 'baja'
order by r.tallos_actual - r.tallos_anterior
