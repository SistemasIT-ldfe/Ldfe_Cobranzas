create type public.invoice_status as enum ('PENDIENTE', 'COBRADA', 'ANULADA');
create type public.payment_status as enum ('PENDIENTE_REVISION', 'APROBADO', 'CORRECCION', 'RECHAZADO', 'REASIGNACION_REQUERIDA');
create type public.user_role as enum ('VENDEDOR', 'COBRANZAS', 'ADMIN');

create table public.profiles (
  id uuid primary key,
  full_name text not null,
  role public.user_role not null,
  route text,
  active boolean not null default true,
  created_at timestamptz not null default now()
);

create table public.invoices (
  id bigint generated always as identity primary key,
  contifico_id text not null unique,
  sequence text not null,
  route text not null,
  customer_id text not null,
  customer_name text not null,
  seller_id uuid references public.profiles(id),
  issued_at timestamptz not null,
  due_at timestamptz,
  total numeric(12,2) not null check (total >= 0),
  balance numeric(12,2) not null check (balance >= 0),
  status public.invoice_status not null,
  raw_payload jsonb not null default '{}'::jsonb,
  synced_at timestamptz not null default now(),
  unique(sequence, contifico_id)
);
create index invoices_route_status_sequence_idx on public.invoices(route, status, sequence);
create index invoices_seller_status_idx on public.invoices(seller_id, status);

create table public.payments (
  id bigint generated always as identity primary key,
  invoice_id bigint not null references public.invoices(id),
  seller_id uuid not null references public.profiles(id),
  amount numeric(12,2) not null check (amount > 0),
  method text not null check (method in ('TRANSFERENCIA', 'CHEQUE', 'EFECTIVO')),
  bank text,
  receipt_number text,
  receipt_url text,
  status public.payment_status not null default 'PENDIENTE_REVISION',
  notes text,
  reviewed_by uuid references public.profiles(id),
  reviewed_at timestamptz,
  created_at timestamptz not null default now()
);
create index payments_invoice_status_idx on public.payments(invoice_id, status);
create index payments_seller_status_idx on public.payments(seller_id, status);

create table public.cash_closings (
  id bigint generated always as identity primary key,
  seller_id uuid not null references public.profiles(id),
  amount numeric(12,2) not null check (amount > 0),
  reported_total numeric(12,2) not null check (reported_total > 0),
  receipt_url text,
  difference_note text,
  status public.payment_status not null default 'PENDIENTE_REVISION',
  created_at timestamptz not null default now(),
  constraint cash_closing_difference_explained check (amount >= reported_total or nullif(trim(coalesce(difference_note,'')), '') is not null)
);

create table public.cash_closing_allocations (
  id bigint generated always as identity primary key,
  cash_closing_id bigint not null references public.cash_closings(id) on delete cascade,
  invoice_id bigint not null references public.invoices(id),
  amount numeric(12,2) not null check (amount > 0),
  assigned_by uuid not null references public.profiles(id),
  comment text not null,
  created_at timestamptz not null default now(),
  unique(cash_closing_id, invoice_id)
);

create table public.audit_logs (
  id bigint generated always as identity primary key,
  actor_id uuid references public.profiles(id),
  action text not null,
  entity_type text not null,
  entity_id text not null,
  comment text,
  detail jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index audit_logs_entity_idx on public.audit_logs(entity_type, entity_id, created_at desc);

create table public.alerts (
  id bigint generated always as identity primary key,
  type text not null,
  message text not null,
  invoice_id bigint references public.invoices(id),
  is_resolved boolean not null default false,
  created_at timestamptz not null default now()
);

create or replace function public.validate_closing_allocation()
returns trigger language plpgsql as $$
declare available numeric(12,2);
begin
  select amount - coalesce((select sum(amount) from public.cash_closing_allocations where cash_closing_id = new.cash_closing_id and id <> coalesce(new.id, -1)), 0)
  into available from public.cash_closings where id = new.cash_closing_id;
  if new.amount > available then raise exception 'La suma de facturas no puede superar el comprobante de cierre'; end if;
  return new;
end; $$;
create trigger cash_closing_allocation_limit before insert or update on public.cash_closing_allocations for each row execute function public.validate_closing_allocation();