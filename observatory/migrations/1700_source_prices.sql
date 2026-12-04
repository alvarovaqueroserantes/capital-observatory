-- 1700 register open market prices (F34) and a daily-close store. Prices are used
-- for descriptive risk metrics only; they are not redistributed and never place
-- orders. Every gate stays open until a provider's terms are reviewed.

INSERT INTO source_registry(
    source_id, name, authority_url, jurisdiction, state, access_method,
    rights_storage, rights_display, rights_redistribution, cadence, rate_limit,
    amendment_signal, history_window, scope_note, cost_note, gates
) VALUES (
    'F34',
    'Open market prices (daily close)',
    'https://stooq.com/',
    'GLOBAL',
    'research',
    'Open daily CSV endpoints (Stooq) or a user-supplied CSV; no paid feed, no redistribution.',
    'Store daily close bars locally with a content hash; user-supplied data stays local.',
    'Display with attribution to the provider; prices are not investment advice.',
    'Open providers terms vary; do not redistribute prices without review.',
    'On demand / daily close; no schedule until a provider terms review is recorded.',
    'Respect the provider rate limits and terms.',
    'Provider corrections appear as revised bars; the store keeps the latest.',
    'Daily history depends on the provider; adjusted series vary.',
    'Descriptive market prices for risk metrics. Symbols are provider-specific; coverage depends on the provider and is never implied.',
    'Open tier has no fee; paid options are out of scope.',
    '{"G1":false,"G2":false,"G3":false,"G4":false,"G5":false,"G6":false,"user_supplied_supported":true,"providers":["yahoo","stooq","local"]}'::jsonb
)
ON CONFLICT (source_id) DO NOTHING;

INSERT INTO source_status(source_id, status, incident)
VALUES ('F34', 'not_connected', 'F34 is research: open/user-supplied prices are supported locally; no schedule and all gates are open.')
ON CONFLICT (source_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS price_bar (
    source text NOT NULL,
    symbol text NOT NULL,
    instrument text,
    bar_date date NOT NULL,
    close numeric,
    open numeric,
    high numeric,
    low numeric,
    volume numeric,
    content_sha256 text,
    retrieved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, symbol, bar_date)
);

CREATE INDEX IF NOT EXISTS price_bar_symbol_idx ON price_bar(symbol, bar_date);
