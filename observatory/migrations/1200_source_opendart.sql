-- 1200 register Korea OpenDART (F18) as a research source. No ingestion yet.

INSERT INTO source_registry(
    source_id, name, authority_url, jurisdiction, state, access_method,
    rights_storage, rights_display, rights_redistribution, cadence, rate_limit,
    amendment_signal, history_window, scope_note, cost_note, gates
) VALUES (
    'F18',
    'Korea OpenDART (FSS)',
    'https://opendart.fss.or.kr/',
    'KR',
    'research',
    'Official OpenDART REST API (free key); manual/bounded calls only.',
    'KOGL/open data; store with source URL and hash.',
    'Display with attribution to OpenDART/FSS.',
    'Korean open data; cite the source. Not a redistribution of a commercial provider.',
    'No schedule. On-demand, key-gated.',
    'OpenDART stated call limits (verify current quota per key).',
    'Amended filings appear as new disclosure entries; linking not yet tested.',
    'Filings, financials, major-shareholder and executive disclosures from OpenDART.',
    'Disclosed filings by covered companies only; not every owner and not a real-time trade feed.',
    'No fee for the open API; a registered key is required.',
    '{"G1":false,"G2":false,"G3":false,"G4":false,"G5":false,"G6":false,"collector_implemented":true,"scheduled":false,"requires_key":true}'::jsonb
)
ON CONFLICT (source_id) DO NOTHING;

INSERT INTO source_status(source_id, status, incident)
VALUES ('F18', 'not_connected', 'OpenDART collector is manual and key-gated; no schedule and all gates open.')
ON CONFLICT (source_id) DO NOTHING;
