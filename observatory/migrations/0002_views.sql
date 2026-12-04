-- 0002 read-only views. CREATE OR REPLACE keeps them idempotent and additive.

-- Read-only bitemporal projection over existing entity/event tables. This is a
-- projection, not a separate graph store; evidence lineage stays in the base
-- tables and every edge carries its validity window and review status.
CREATE OR REPLACE VIEW entity_graph_edge AS
SELECT 'entity_link'::text AS edge_kind,
       subject_entity_id AS from_entity_id,
       object_entity_id AS to_entity_id,
       relation_type,
       valid_from,
       valid_to,
       review_status,
       evidence_version_id
FROM entity_link
UNION ALL
SELECT 'economic_event'::text AS edge_kind,
       subject_entity_id AS from_entity_id,
       issuer_entity_id AS to_entity_id,
       event_kind AS relation_type,
       NULL::date AS valid_from,
       NULL::date AS valid_to,
       'pending'::text AS review_status,
       NULL::bigint AS evidence_version_id
FROM economic_event
WHERE subject_entity_id IS NOT NULL AND issuer_entity_id IS NOT NULL;

CREATE OR REPLACE VIEW reviewed_events AS
SELECT ev.event_id, ev.event_kind, ev.economic_at, ev.period_end_at,
       v.event_version_id, v.facts, v.available_at, v.review_status
FROM economic_event ev
JOIN LATERAL (
    SELECT * FROM event_version v
    WHERE v.event_id = ev.event_id AND v.review_status = 'approved'
      AND v.superseded_at IS NULL
    ORDER BY v.version_number DESC LIMIT 1
) v ON true;
