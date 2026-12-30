-- ¿Cuántos días pasan entre el pedido y el despacho? (los anulados se cuentan aparte)
select count(*) as pedidos,
       sum(case when estado = 'anulado' then 1 else 0 end) as anulados,
       round(avg(1.0 * dias_despacho), 1) as dias_promedio,
       min(dias_despacho) as dias_minimo,
       max(dias_despacho) as dias_maximo
from fact_pedidos
