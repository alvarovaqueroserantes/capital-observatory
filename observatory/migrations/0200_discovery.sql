-- 0200 community discovery leads. These are leads for human review, never
-- filing facts. They are intentionally not foreign-keyed to source_registry so
-- that community platforms are not presented as official observatory sources.

CREATE TABLE IF NOT EXISTS discovery_lead (
    lead_id bigserial PRIMARY KEY,
    source_id text NOT NULL,
    native_id text NOT NULL,
    url text NOT NULL,
    title text,
    snippet text,
    occurred_at timestamptz,
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    content_sha256 text,
    sentiment_score numeric(5,4),
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    review_status text NOT NULL DEFAULT 'lead'
        CHECK (review_status IN ('lead','promoted','discarded')),
    UNIQUE (source_id, native_id)
);

CREATE INDEX IF NOT EXISTS discovery_lead_source_idx
    ON discovery_lead(source_id, first_seen_at DESC);

-- Register the community-discovery family (F32) in the catalog for visibility.
INSERT INTO source_registry(
    source_id, name, authority_url, jurisdiction, state, access_method,
    rights_storage, rights_display, rights_redistribution, cadence, rate_limit,
    amendment_signal, history_window, scope_note, cost_note, gates
) VALUES (
    'F32',
    'Community and news discovery (HN, GDELT, ValuePickr)',
    'https://hn.algolia.com/api/v1/',
    'GLOBAL',
    'research',
    'Public APIs/RSS (Hacker News Algolia, GDELT 2.0, ValuePickr Discourse JSON); leads only, manual/bounded.',
    'Store source URL/ID, timestamp, hash and a minimal snippet, not full copies; honor deletions and opt-outs.',
    'Display source identity and link back to the original; never present a lead as a filing fact.',
    'No redistribution of third-party community content; leads are internal and attributed.',
    'No schedule. On-demand discovery only.',
    'Respect each platform rate limit and terms (HN Algolia, GDELT, Discourse).',
    'Edits/deletions at the source are the amendment signal; not yet handled.',
    'Live feeds with platform-dependent history.',
    'Discovery leads only. Anonymous anecdotes, screenshots and untranscribed video cannot establish a trade or return.',
    'No fee for the listed public endpoints.',
    '{"G1":false,"G2":false,"G3":false,"G4":false,"G5":false,"G6":false,"collector_implemented":true,"scheduled":false}'::jsonb
)
ON CONFLICT (source_id) DO NOTHING;

INSERT INTO source_status(source_id, status, incident)
VALUES ('F32', 'not_connected', 'Discovery collectors are manual; leads are not facts and no schedule exists.')
ON CONFLICT (source_id) DO NOTHING;
