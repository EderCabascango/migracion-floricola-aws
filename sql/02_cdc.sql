create table if not exists cambios (
  seq bigserial primary key,
  tabla text not null,
  operacion text not null,
  fila_id uuid not null,
  datos jsonb not null,
  cambiado_en timestamptz not null default now()
);
create or replace function registrar_cambio() returns trigger language plpgsql as $$
declare f record;
begin
  if tg_op = 'DELETE' then f := old; else f := new; end if;
  insert into cambios(tabla, operacion, fila_id, datos) values (tg_table_name, tg_op, f.id, to_jsonb(f));
  return f;
end $$;
do $$ declare t text;
begin
  foreach t in array array['clientes','pedidos','facturas','factura_lineas','pedido_lineas'] loop
    execute format('drop trigger if exists cdc on %I', t);
    execute format('create trigger cdc after insert or update or delete on %I for each row execute function registrar_cambio()', t);
  end loop;
end $$;
