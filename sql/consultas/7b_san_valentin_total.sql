-- ¿Cuántos tallos en total? El rango total sale de sumar cada temporada, no de sumar los mínimos y máximos.
select round(least(sum(segun_2024), sum(segun_2025), sum(segun_2026)))    as tallos_minimo,
       round((sum(segun_2024) + sum(segun_2025) + sum(segun_2026)) / 3)   as tallos_esperados,
       round(greatest(sum(segun_2024), sum(segun_2025), sum(segun_2026))) as tallos_maximo,
       max(temporadas_usadas) as temporadas_usadas
from proy_san_valentin
