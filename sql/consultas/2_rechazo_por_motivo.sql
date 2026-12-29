-- ¿Cuánta flor se rechaza para exportación y por qué motivo? (porcentaje sobre el total cosechado)
select m.nombre as motivo, sum(r.tallos) as tallos,
       round(100.0 * sum(r.tallos) / (select sum(tallos_totales) from fact_cosecha), 2) as pct_de_lo_cosechado
from fact_rechazo r
join dim_motivo m on m.motivo_id = r.motivo_id
group by m.nombre
order by tallos desc
