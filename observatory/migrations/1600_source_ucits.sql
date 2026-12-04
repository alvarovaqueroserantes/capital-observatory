-- 1600 register European / UCITS fund holdings (F35) and a local fund-holdings
-- store. User-supplied holdings are supported locally; no provider fetch is
-- enabled and every gate stays open.

INSERT INTO source_registry(
    source_id, name, authority_url, jurisdiction, state, access_method,
    rights_storage, rights_display, rights_redistribution, cadence, rate_limit,
    amendment_signal, history_window, scope_note, cost_note, gates
) VALUES (
    'F35',
    'European / UCITS fund holdings (provider or user-supplied)',
    'https://www.esma.europa.eu/',
    'EU',
    'research',
    'User-supplied or provider fund holdings files (normalized to a schedule); no automated provider fetch is enabled.',
    'Store a normalized holdings schedule; user-supplied data stays local. Provider data storage is gated by its own terms.',
    'Display with attribution to the fund/provider and show the schedule date.',
    'Provider redistribution terms vary and must be reviewed before any redistribution.',
    'Per fund publication; no schedule until a provider is approved.',
    'Respect each provider terms and rate limits.',
    'Amended holdings appear as a new schedule date; versioning is not yet automated.',
    'Fund factsheets and CSV files vary by provider.',
    'European / UCITS funds are not in EDGAR; look-through needs provider or user-supplied holdings. A schedule is a snapshot at a date, never a transaction.',
    'User-supplied data has no fee; provider data may have a cost.',
    '{"G1":false,"G2":false,"G3":false,"G4":false,"G5":false,"G6":false,"user_supplied_supported":true,"provider_automated":false}'::jsonb
)
ON CONFLICT (source_id) DO NOTHING;

INSERT INTO source_status(source_id, status, incident)
VALUES ('F35', 'not_connected', 'F35 is research: user-supplied fund holdings are supported locally; no provider fetch is enabled and all gates are open.')
ON CONFLICT (source_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS fund_holdings (
    scheme text NOT NULL,
    identifier text NOT NULL,
    source text NOT NULL,
    as_of date,
    fund_name text,
    holdings jsonb NOT NULL,
    content_sha256 text,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scheme, identifier, source)
);
