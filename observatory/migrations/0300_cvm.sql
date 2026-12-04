-- 0300 register Brazil CVM open data (F19) as a research source.

INSERT INTO source_registry(
    source_id, name, authority_url, jurisdiction, state, access_method,
    rights_storage, rights_display, rights_redistribution, cadence, rate_limit,
    amendment_signal, history_window, scope_note, cost_note, gates
) VALUES (
    'F19',
    'Brazil CVM open data',
    'https://dados.cvm.gov.br/dados/CIA_ABERTA/',
    'BR',
    'research',
    'Official CVM open-data bulk CSV/ZIP; manual/bounded downloads only.',
    'Open data; store originals with source URL and hash.',
    'Display with attribution to the CVM dataset.',
    'Brazilian open data; cite the source. Not a redistribution of a commercial provider.',
    'No schedule. Refresh on demand.',
    'Public bulk endpoints; be polite and cache.',
    'Amended filings appear as new documents; linking not yet tested.',
    'CVM publishes listed-company registry, documents and events; coverage varies by dataset.',
    'Issuer identity and disclosed events only. CVM does not list every owner of every company, and aggregate holdings cannot identify each trader.',
    'No fee for the open data.',
    '{"G1":false,"G2":false,"G3":false,"G4":false,"G5":false,"G6":false,"collector_implemented":true,"scheduled":false}'::jsonb
)
ON CONFLICT (source_id) DO NOTHING;

INSERT INTO source_status(source_id, status, incident)
VALUES ('F19', 'not_connected', 'CVM collector is manual; no schedule and all gates open.')
ON CONFLICT (source_id) DO NOTHING;
