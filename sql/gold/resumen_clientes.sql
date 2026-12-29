-- ¿Qué clientes compran menos que antes? Últimos 12 meses contra los 12 anteriores, en dinero.
-- Los meses se cuentan desde la última fecha con ventas de la empresa, no desde hoy.
with corte as (
  select max(fecha) as hasta,
         add_months(max(fecha), -:meses)     as medio,
         add_months(max(fecha), -2 * :meses) as desde
  from fact_ventas
),
compras as (
  select
    c.cliente_id,
    max(v.fecha) as ultima_compra,
    coalesce(sum(case when v.fecha > k.medio then v.monto end), 0) as monto_actual,
    coalesce(sum(case when v.fecha > k.desde and v.fecha <= k.medio then v.monto end), 0) as monto_anterior
  from dim_cliente c
  cross join corte k
  left join fact_ventas v on v.cliente_id = c.cliente_id
  group by c.cliente_id
)
select
  p.cliente_id,
  k.hasta as periodo_hasta,
  p.ultima_compra,
  p.monto_anterior,
  p.monto_actual,
  cast(100 * (p.monto_actual / nullif(p.monto_anterior, 0) - 1) as decimal(12,1)) as variacion_pct,
  case
    when p.monto_anterior = 0 then 'nuevo'
    when p.monto_actual <= p.monto_anterior * (1 - :umbral_baja) then 'baja'
    when p.monto_actual >= p.monto_anterior * (1 + :umbral_sube) then 'sube'
    else 'estable'
  end as estado
from compras p
cross join corte k
