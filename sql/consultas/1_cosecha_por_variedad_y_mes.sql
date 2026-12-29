-- ¿Cuántos tallos se cosechan por variedad y mes? (ejemplo: 2026)
select f.mes, v.nombre as variedad, sum(c.tallos_totales) as tallos
from fact_cosecha c
join dim_fecha f on f.fecha = c.fecha
join dim_variedad v on v.variedad_id = c.variedad_id
where f.anio = 2026
group by f.mes, v.nombre
order by f.mes, tallos desc
