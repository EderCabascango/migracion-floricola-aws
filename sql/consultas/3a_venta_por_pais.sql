-- ¿Cuánto se vende por país?
select c.pais, count(distinct c.cliente_id) as clientes, sum(v.tallos) as tallos, round(sum(v.monto), 2) as monto
from fact_ventas v
join dim_cliente c on c.cliente_id = v.cliente_id
group by c.pais
order by monto desc
