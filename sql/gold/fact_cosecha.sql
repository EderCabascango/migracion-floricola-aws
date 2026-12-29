-- ¿Cuántos tallos se cosecharon y cuántos sirven para exportar? Una fila por línea de recepción del ERP.
select
  l.id          as recepcion_linea_id,
  r.fecha,
  r.cultivo_id  as finca_id,
  l.variedad_id,
  l.largo_cm,
  l.tallos_totales,
  coalesce(l.tallos_exportacion, 0) as tallos_exportables,
  coalesce(l.tallos_nacional, 0)    as tallos_rechazados
from silver_recepcion_lineas l
join silver_recepciones r on r.id = l.recepcion_id
where r.estado <> 'anulada'
