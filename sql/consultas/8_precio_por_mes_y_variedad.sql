-- ¿A qué precio promedio por tallo se vende cada variedad, mes a mes? (ejemplo: 2026; precio de finca)
select f.mes, d.nombre as variedad, sum(v.tallos) as tallos,
       round(sum(v.monto) / sum(v.tallos), 4) as precio_promedio_por_tallo
from fact_ventas v
join dim_fecha f on f.fecha = v.fecha
join dim_variedad d on d.variedad_id = v.variedad_id
where f.anio = 2026
group by f.mes, d.nombre
order by f.mes, variedad
