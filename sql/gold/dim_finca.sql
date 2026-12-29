-- ¿De qué finca viene la flor, y es propia? Una fila por finca (en el ERP se llama cultivo).
select id as finca_id, codigo, nombre, es_propio as es_propia
from silver_cultivos
