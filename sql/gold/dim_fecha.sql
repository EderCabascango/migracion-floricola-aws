-- ¿Qué día, mes y año es, y cae en la temporada de San Valentín? Una fila por día, en años completos.
with limites as (
  select min(fecha) as primera, max(fecha) as ultima
  from (select fecha from silver_facturas union all select fecha from silver_recepciones
        union all select fecha_pedido from silver_pedidos union all select fecha_despacho from silver_pedidos)
),
dias as (
  select explode(sequence(make_date(year(primera), 1, 1), make_date(year(ultima), 12, 31))) as fecha
  from limites
)
select
  fecha,
  year(fecha)    as anio,
  quarter(fecha) as trimestre,
  month(fecha)   as mes,
  element_at(array('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
                   'septiembre', 'octubre', 'noviembre', 'diciembre'), month(fecha)) as nombre_mes,
  -- la ventana (:sv_inicio a :sv_fin, mes-día, ambos incluidos) está en config/negocio.json
  case when date_format(fecha, 'MM-dd') between :sv_inicio and :sv_fin
       then 'San Valentín' else 'Resto del año' end as temporada
from dias
