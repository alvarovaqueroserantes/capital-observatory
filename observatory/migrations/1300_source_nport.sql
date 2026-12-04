-- 1300 register SEC N-PORT / N-PORT-P fund holdings (F33) as a research source.
-- No ingestion: this only makes the source visible with its rights metadata and
-- all gates open. Activation stays a separate, explicit action.

INSERT INTO source_registry(
    source_id, name, authority_url, jurisdiction, state, access_method,
    rights_storage, rights_display, rights_redistribution, cadence, rate_limit,
    amendment_signal, history_window, scope_note, cost_note, gates
) VALUES (
    'F33',
    'SEC N-PORT / N-PORT-P fund holdings',
    'https://www.sec.gov/edgar',
    'US',
    'research',
    'Official SEC EDGAR full-submission XML; publish date + bounded fetch only.',
    'US government public filings; store the original XML with its SHA-256 and URL.',
    'Display with attribution to the filer and SEC; show the report period.',
    'US public filings; not a redistribution of a commercial provider.',
    'Per published filing; funds file N-PORT-P at each fiscal quarter end with a delay.',
    'Follow SEC fair-access limits and the declared User-Agent.',
    'Amended filings (N-PORT/A) appear as separate accessions; linking not yet tested.',
    'Quarterly public fund schedules; confidential monthly N-PORT is not public.',
    'Registered-fund self-reported portfolio schedules at a period end; a snapshot, not a transaction, and registered/UCITS funds outside the US are not covered.',
    'No fee for EDGAR; parsing and storage cost is local.',
    '{"G1":false,"G2":false,"G3":false,"G4":false,"G5":false,"G6":false,"collector_implemented":true,"scheduled":false,"parser_only":true}'::jsonb
)
ON CONFLICT (source_id) DO NOTHING;

INSERT INTO source_status(source_id, status, incident)
VALUES ('F33', 'not_connected', 'N-PORT parser and preview exist; no collection, no schedule and all gates open.')
ON CONFLICT (source_id) DO NOTHING;
