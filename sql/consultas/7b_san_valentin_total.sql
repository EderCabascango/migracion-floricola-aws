-- ¿Cuántos tallos en total? El rango total sale de sumar cada temporada, no de sumar los mínimos y máximos.
select max(temporada) as temporada,
       round(least(sum(segun_1), sum(segun_2), sum(segun_3)))    as tallos_minimo,
       round((sum(segun_1) + sum(segun_2) + sum(segun_3)) / 3)   as tallos_esperados,
       round(greatest(sum(segun_1), sum(segun_2), sum(segun_3))) as tallos_maximo,
       max(temporadas_usadas) as temporadas_usadas
from proy_san_valentin
