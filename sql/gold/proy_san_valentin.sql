-- ¿Cuántos tallos de cada variedad se esperan para el próximo San Valentín? Es un rango, no una cifra segura.
-- Usa las tres últimas temporadas COMPLETAS (1 = la más antigua, 3 = la última) y proyecta la siguiente.
-- g = crecimiento anual de la empresa: tallos del año 3 entre los del año 1, los dos desde enero hasta el mismo mes y día.
-- Para el total de la empresa se suman las columnas segun_*, no mínimo ni máximo:
-- el menor de una variedad puede venir de un año distinto al de otra.
with datos as (
  select min(fecha) as primera, max(fecha) as ultima from fact_ventas
),
completas as (   -- una temporada cuenta solo si hay ventas registradas desde antes de que empiece hasta que termina
  select a.anio, row_number() over (order by a.anio desc) as hace
  from (select distinct anio from dim_fecha) a
  cross join datos d
  where d.primera <= to_date(concat(a.anio, '-', :sv_inicio))
    and d.ultima  >= to_date(concat(a.anio, '-', :sv_fin))
),
periodo as (
  select max(case when hace = 3 then anio end) as anio_1,
         max(case when hace = 2 then anio end) as anio_2,
         max(case when hace = 1 then anio end) as anio_3,
         count(case when hace <= 3 then 1 end) as temporadas_usadas
  from completas
),
corte as (       -- mes y día de la última venta del año 3
  select date_format(max(v.fecha), 'MM-dd') as hasta
  from fact_ventas v join periodo p on year(v.fecha) = p.anio_3
),
crecimiento as (
  select sqrt(sum(case when year(v.fecha) = p.anio_3 then v.tallos end)
              / nullif(sum(case when year(v.fecha) = p.anio_1 then v.tallos end), 0)) as g
  from fact_ventas v cross join periodo p cross join corte c
  where date_format(v.fecha, 'MM-dd') <= c.hasta
),
temporadas as (
  select
    d.variedad_id,
    coalesce(sum(case when f.anio = p.anio_1 then v.tallos end), 0) as tallos_1,
    coalesce(sum(case when f.anio = p.anio_2 then v.tallos end), 0) as tallos_2,
    coalesce(sum(case when f.anio = p.anio_3 then v.tallos end), 0) as tallos_3
  from dim_variedad d
  cross join periodo p
  left join (fact_ventas v join dim_fecha f on f.fecha = v.fecha and f.temporada = 'San Valentín')
    on v.variedad_id = d.variedad_id
  group by d.variedad_id
),
llevadas as (
  select t.*, c.g,
    cast(t.tallos_1 * power(c.g, 3) as decimal(14,2)) as segun_1,
    cast(t.tallos_2 * power(c.g, 2) as decimal(14,2)) as segun_2,
    cast(t.tallos_3 * c.g           as decimal(14,2)) as segun_3
  from temporadas t cross join crecimiento c
)
select
  l.variedad_id,
  p.anio_3 + 1 as temporada,
  cast(round((l.segun_1 + l.segun_2 + l.segun_3) / 3) as bigint)  as tallos_esperados,
  cast(round(least(l.segun_1, l.segun_2, l.segun_3)) as bigint)    as tallos_minimo,
  cast(round(greatest(l.segun_1, l.segun_2, l.segun_3)) as bigint) as tallos_maximo,
  p.anio_1, l.tallos_1, l.segun_1,
  p.anio_2, l.tallos_2, l.segun_2,
  p.anio_3, l.tallos_3, l.segun_3,
  l.g as crecimiento_anual,
  p.temporadas_usadas,
  case when p.temporadas_usadas = 3
       then concat('Estimación con solo 3 temporadas (', p.anio_1, ' a ', p.anio_3, '): usar el rango')
       else concat('Sin proyección: hay ', p.temporadas_usadas, ' temporadas completas y hacen falta 3') end as nota
from llevadas l cross join periodo p
