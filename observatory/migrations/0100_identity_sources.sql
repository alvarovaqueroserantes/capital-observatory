-- 0100 register the identity spine sources (GLEIF and Companies House PSC).
-- Research-only metadata: no collector is scheduled and all gates stay open.

INSERT INTO source_registry(
    source_id, name, authority_url, jurisdiction, state, access_method,
    rights_storage, rights_display, rights_redistribution, cadence, rate_limit,
    amendment_signal, history_window, scope_note, cost_note, gates
) VALUES (
    'F28',
    'GLEIF LEI and UK Companies House PSC',
    'https://www.gleif.org/en/lei-data/gleif-api',
    'GLOBAL',
    'research',
    'Official GLEIF API/bulk for legal-entity identifiers and who-owns-whom; UK Companies House API (key required) for PSC. Manual/bounded calls only.',
    'Open-data terms permit storage; keep attribution and the GLEIF Level 2 relationship ROC policy.',
    'LEI Level 1 and legal-entity names are display-safe; PSC is personal data and needs care.',
    'GLEIF open data is redistributable under its terms; Companies House data is OGL-style with personal-data limits.',
    'No schedule. Refresh identity records manually on demand.',
    'GLEIF API fair-use; Companies House keyed rate limits.',
    'LEI status changes and PSC cessations are the amendment signals; not yet linked.',
    'GLEIF LEI reference data and Level 2 relationships; Companies House PSC since 2016.',
    'Legal-entity identity and recorded control relationships only. Not a universal beneficial-owner register and not a position/trade source.',
    'No fee for GLEIF or Companies House; engineering and validation time only.',
    '{"G1":false,"G2":false,"G3":false,"G4":false,"G5":false,"G6":false,"collector_implemented":true,"scheduled":false}'::jsonb
)
ON CONFLICT (source_id) DO NOTHING;

INSERT INTO source_status(source_id, status, incident)
VALUES ('F28', 'not_connected', 'Identity collector is manual; no scheduled collection and all gates open.')
ON CONFLICT (source_id) DO NOTHING;
