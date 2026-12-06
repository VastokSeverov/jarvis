-- Runs on every start. Everything is "if not exists", so it is safe to repeat,
-- and your existing JARVIS data is kept.

create table if not exists items (
  id         bigserial primary key,
  kind       text not null default 'task',      -- task | deadline | birthday | event
  title      text not null,
  due_date   date,
  due_time   time,
  yearly     boolean not null default false,
  offsets    int[] not null default '{0}',      -- days before the due date to remind
  done       boolean not null default false,
  created_at timestamptz not null default now()
);
alter table items add column if not exists repeat text;          -- daily | weekly | monthly | yearly
update items set repeat = 'yearly' where yearly and repeat is null;
alter table items add column if not exists done_at timestamptz;  -- v5: for the evening progress report

create table if not exists reminders (
  id          bigserial primary key,
  item_id     bigint not null references items(id) on delete cascade,
  remind_at   timestamptz not null,
  days_before int not null,
  sent        boolean not null default false
);
create index if not exists reminders_due_idx on reminders (remind_at) where not sent;

create table if not exists notes (
  id         bigserial primary key,
  content    text not null,
  created_at timestamptz not null default now()
);
alter table notes add column if not exists kind text not null default 'fact';  -- fact | instruction

create table if not exists messages (
  id         bigserial primary key,
  role       text not null,
  content    text not null,
  created_at timestamptz not null default now()
);

-- v5 ---------------------------------------------------------------------
create table if not exists documents (
  id         bigserial primary key,
  name       text not null,
  mime       text,
  path       text,                 -- the original file, on the Mac
  content    text not null default '',
  summary    text not null default '',
  origin     text not null default 'received',   -- received | created | edited
  created_at timestamptz not null default now()
);

create table if not exists quotes (
  id         bigserial primary key,
  content    text not null,
  created_at timestamptz not null default now()
);

create table if not exists health_log (
  id         bigserial primary key,
  kind       text not null,        -- meal | workout | weight
  content    text not null default '',
  kcal       int,
  protein    int,
  minutes    int,
  kg         numeric(5,1),
  at         timestamptz not null default now()
);

create table if not exists pending (
  id         bigserial primary key,
  kind       text not null,
  payload    jsonb not null,
  status     text not null default 'waiting',   -- waiting | done | rejected
  created_at timestamptz not null default now()
);

-- search indexes for /recall (word search in any language)
create index if not exists messages_search_idx on messages using gin (to_tsvector('simple', content));
create index if not exists notes_search_idx on notes using gin (to_tsvector('simple', content));
create index if not exists documents_search_idx on documents using gin (to_tsvector('simple', name || ' ' || summary || ' ' || content));

-- lock every table against Supabase's public web API (the bot connects directly, so it is unaffected)
alter table items enable row level security;
alter table reminders enable row level security;
alter table notes enable row level security;
alter table messages enable row level security;
alter table documents enable row level security;
alter table quotes enable row level security;
alter table health_log enable row level security;
alter table pending enable row level security;

-- v6: messages/emails already checked for deadlines (so you never get the same card twice)
create table if not exists scouted (
  source     text not null,
  ref        text not null,
  created_at timestamptz not null default now(),
  primary key (source, ref)
);
alter table scouted enable row level security;
