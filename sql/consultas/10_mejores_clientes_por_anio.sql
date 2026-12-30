-- ¿Quiénes fueron los 3 mejores clientes de cada año?
with ventas as (
  select
    year(f.fecha)          as anio,
    c.nombre               as cliente,
    round(sum(f.monto), 2) as venta
  from fact_ventas f
  join dim_cliente c on c.cliente_id = f.cliente_id
  group by year(f.fecha), c.nombre
),
ranking as (
  select
    anio,
    cliente,
    venta,
    row_number() over (partition by anio order by venta desc) as puesto
  from ventas
)
select *
from ranking
where puesto <= 3
order by anio, puesto
