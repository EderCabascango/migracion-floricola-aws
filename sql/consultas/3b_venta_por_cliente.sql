-- ¿Quiénes son los clientes que más compran?
select c.nombre as cliente, c.pais, round(sum(v.monto), 2) as venta_a_precio_de_finca
from fact_ventas v
join dim_cliente c on c.cliente_id = v.cliente_id
group by c.nombre, c.pais
order by venta_a_precio_de_finca desc
limit 10
