-- ¿Qué variedad trae más dinero?
select d.nombre as variedad, sum(v.tallos) as tallos, round(sum(v.monto), 2) as venta_a_precio_de_finca,
       round(100.0 * sum(v.monto) / (select sum(monto) from fact_ventas), 1) as pct_del_dinero
from fact_ventas v
join dim_variedad d on d.variedad_id = v.variedad_id
group by d.nombre
order by venta_a_precio_de_finca desc
