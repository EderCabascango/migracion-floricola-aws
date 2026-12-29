-- ¿Quién es el cliente y de qué país? Una fila por cliente ya unificado, con el país oficial.
select id as cliente_id, nombre, pais, pais_original
from silver_clientes
