-- ¿Cuántos tallos de cada variedad se esperan para el próximo San Valentín?
select v.nombre as variedad, p.tallos_minimo, p.tallos_esperados, p.tallos_maximo, p.nota
from proy_san_valentin p
join dim_variedad v on v.variedad_id = p.variedad_id
order by p.tallos_esperados desc
