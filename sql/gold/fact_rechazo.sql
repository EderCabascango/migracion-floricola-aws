-- ¿Cuántos tallos se rechazaron para exportación y por qué motivo? Una fila por devolución.
select
  d.id          as devolucion_id,
  r.fecha,
  r.cultivo_id  as finca_id,
  l.variedad_id,
  d.motivo_id,
  coalesce(d.tallos, 0) as tallos
from silver_recepcion_devoluciones d
join silver_recepcion_lineas l on l.id = d.linea_id
join silver_recepciones r on r.id = l.recepcion_id
where r.estado <> 'anulada'
