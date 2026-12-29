-- ¿Cuántos tallos de cada variedad se esperan para San Valentín de 2027? Es un rango, no una cifra segura.
-- g = crecimiento anual de la empresa = raíz de (tallos vendidos en 2026 / tallos vendidos en 2024), años completos.
-- Cada temporada se lleva a 2027 con g. Para el total de la empresa se suman las columnas segun_*, no minimo ni maximo:
-- el menor de una variedad puede venir de un año distinto al de otra.
with crecimiento as (
  select sqrt(sum(case when year(fecha) = 2026 then tallos end)
              / nullif(sum(case when year(fecha) = 2024 then tallos end), 0)) as g
  from fact_ventas
),
temporadas as (
  select
    d.variedad_id,
    coalesce(sum(case when f.anio = 2024 then v.tallos end), 0) as tallos_2024,
    coalesce(sum(case when f.anio = 2025 then v.tallos end), 0) as tallos_2025,
    coalesce(sum(case when f.anio = 2026 then v.tallos end), 0) as tallos_2026
  from dim_variedad d
  left join (fact_ventas v join dim_fecha f on f.fecha = v.fecha and f.temporada = 'San Valentín')
    on v.variedad_id = d.variedad_id
  group by d.variedad_id
),
llevadas as (
  select t.*, c.g,
    cast(t.tallos_2024 * power(c.g, 3) as decimal(14,2)) as segun_2024,
    cast(t.tallos_2025 * power(c.g, 2) as decimal(14,2)) as segun_2025,
    cast(t.tallos_2026 * c.g           as decimal(14,2)) as segun_2026
  from temporadas t cross join crecimiento c
)
select
  variedad_id,
  2027 as temporada,
  cast(round((segun_2024 + segun_2025 + segun_2026) / 3) as bigint)  as tallos_esperados,
  cast(round(least(segun_2024, segun_2025, segun_2026)) as bigint)    as tallos_minimo,
  cast(round(greatest(segun_2024, segun_2025, segun_2026)) as bigint) as tallos_maximo,
  segun_2024, segun_2025, segun_2026,
  tallos_2024, tallos_2025, tallos_2026,
  g as crecimiento_anual,
  3 as temporadas_usadas,
  'Estimación con solo 3 temporadas (2024 a 2026): usar el rango' as nota
from llevadas
