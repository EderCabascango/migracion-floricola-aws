-- ¿Qué clientes compran menos que antes? Últimos 12 meses contra los 12 anteriores, medido en TALLOS.
-- Los meses se cuentan desde la última fecha con ventas de la empresa, no desde hoy.
-- El dinero (venta a precio de finca) va al lado solo como información: no decide el estado.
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
    coalesce(sum(case when v.fecha > k.medio then v.tallos end), 0) as tallos_actual,
    coalesce(sum(case when v.fecha > k.desde and v.fecha <= k.medio then v.tallos end), 0) as tallos_anterior,
    coalesce(sum(case when v.fecha > k.medio then v.monto end), 0) as venta_finca_actual,
    coalesce(sum(case when v.fecha > k.desde and v.fecha <= k.medio then v.monto end), 0) as venta_finca_anterior
  from dim_cliente c
  cross join corte k
  left join fact_ventas v on v.cliente_id = c.cliente_id
  group by c.cliente_id
)
select
  p.cliente_id,
  k.hasta as periodo_hasta,
  p.ultima_compra,
  p.tallos_anterior,
  p.tallos_actual,
  cast(100.0 * (p.tallos_actual - p.tallos_anterior) / nullif(p.tallos_anterior, 0) as decimal(12,1)) as variacion_pct,
  case
    when p.tallos_anterior = 0 then 'nuevo'
    when p.tallos_actual <= p.tallos_anterior * (1 - :umbral_baja) then 'baja'
    when p.tallos_actual >= p.tallos_anterior * (1 + :umbral_sube) then 'sube'
    else 'estable'
  end as estado,
  p.venta_finca_anterior,
  p.venta_finca_actual
from compras p
cross join corte k
