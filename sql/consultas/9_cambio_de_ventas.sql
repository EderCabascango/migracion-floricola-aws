-- ¿Cuánto del cambio de ventas entre años viene de vender más tallos y cuánto de precio? (venta a precio de finca)
-- Todos los años se cortan en el mes y día de la última venta, para comparar periodos iguales.
-- por_tallos  = tallos de más o de menos, al precio promedio del año anterior
-- por_precio  = mismo producto (variedad, largo, mes y temporada) a otro precio
-- por_mezcla  = se vendió en otra época o se vendieron otros productos: cambia el promedio sin cambiar los precios
with corte as (
  select max(month(fecha) * 100 + day(fecha)) as mes_dia
  from fact_ventas where year(fecha) = (select max(year(fecha)) from fact_ventas)
),
celdas as (
  select f.anio, v.variedad_id, v.largo_cm, f.mes, f.temporada, sum(v.tallos) as tallos, sum(v.monto) as venta
  from fact_ventas v
  join dim_fecha f on f.fecha = v.fecha
  cross join corte c
  where month(v.fecha) * 100 + day(v.fecha) <= c.mes_dia
  group by f.anio, v.variedad_id, v.largo_cm, f.mes, f.temporada
),
anios as (
  select anio, sum(tallos) as tallos, sum(venta) as venta from celdas group by anio
),
precio as (
  select n.anio, sum(n.venta - n.tallos * a.venta / a.tallos) as por_precio
  from celdas n
  join celdas a on a.anio = n.anio - 1 and a.variedad_id = n.variedad_id and a.largo_cm = n.largo_cm
               and a.mes = n.mes and a.temporada = n.temporada
  group by n.anio
)
select n.anio,
       round(a.venta, 2) as venta_anterior,
       round(n.venta, 2) as venta_actual,
       round(n.venta - a.venta, 2) as cambio,
       round((n.tallos - a.tallos) * a.venta / a.tallos, 2) as por_tallos,
       round(p.por_precio, 2) as por_precio,
       round(n.venta - a.venta - (n.tallos - a.tallos) * a.venta / a.tallos - p.por_precio, 2) as por_mezcla
from anios n
join anios a on a.anio = n.anio - 1
join precio p on p.anio = n.anio
order by n.anio
