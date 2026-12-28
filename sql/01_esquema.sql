-- Esquema de origen simplificado, datos sinteticos (lo genera generador/generar.py)
create table variedades (
  id uuid primary key,
  empresa_id uuid,
  nombre text,
  activo boolean
);
create table productos (
  id uuid primary key,
  empresa_id uuid,
  codigo text,
  nombre_comercial text,
  es_compuesto boolean,
  variedad_id uuid,
  largo_cm integer,
  tallos_por_ramo integer,
  activo boolean
);
create table clientes (
  id uuid primary key,
  empresa_id uuid,
  nombre text,
  tipo text,
  pais text,
  id_fiscal text,
  correo text,
  activo boolean
);
create table motivos_devolucion (
  id uuid primary key,
  empresa_id uuid,
  nombre text,
  activo boolean
);
create table cultivos (
  id uuid primary key,
  empresa_id uuid,
  codigo text,
  nombre text,
  es_propio boolean,
  activo boolean
);
create table recepciones (
  id uuid primary key,
  empresa_id uuid,
  numero integer,
  cultivo_id uuid,
  fecha date,
  estado text,
  anulado_en timestamp,
  modificado_en timestamp
);
create table recepcion_lineas (
  id uuid primary key,
  empresa_id uuid,
  recepcion_id uuid,
  variedad_id uuid,
  largo_cm integer,
  tallos_totales integer,
  tallos_exportacion integer,
  tallos_nacional integer
);
create table lotes (
  id uuid primary key,
  empresa_id uuid,
  codigo text,
  recepcion_linea_id uuid,
  variedad_id uuid,
  largo_cm integer,
  tallos_iniciales integer,
  fecha_ingreso date
);
create table recepcion_devoluciones (
  id uuid primary key,
  empresa_id uuid,
  linea_id uuid,
  motivo_id uuid,
  tallos integer
);
create table pedidos (
  id uuid primary key,
  empresa_id uuid,
  numero integer,
  tipo text,
  cliente_id uuid,
  fecha_pedido date,
  fecha_despacho date,
  estado text,
  anulado_en timestamp,
  modificado_en timestamp
);
create table pedido_lineas (
  id uuid primary key,
  empresa_id uuid,
  pedido_id uuid,
  producto_id uuid,
  variedad_id uuid,
  largo_cm integer,
  tallos_por_bonche integer,
  bonches integer,
  precio_tallo numeric(14,4)
);
create table facturas (
  id uuid primary key,
  empresa_id uuid,
  secuencial integer,
  numero text,
  cliente_id uuid,
  fecha date,
  fecha_vencimiento date,
  subtotal numeric(14,4),
  iva numeric(14,4),
  total numeric(14,4),
  estado text,
  anulado_en timestamp,
  modificado_en timestamp
);
create table factura_lineas (
  id uuid primary key,
  empresa_id uuid,
  factura_id uuid,
  rubro text,
  variedad_id uuid,
  largo_cm integer,
  cantidad integer,
  precio_unitario numeric(14,4),
  base numeric(14,4),
  iva numeric(14,4)
);
