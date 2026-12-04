-- 0500 human review decisions. Promotion to an approved event is a separate,
-- explicit step; recording a decision here never creates or changes an event.

CREATE TABLE IF NOT EXISTS review_decision (
    decision_id bigserial PRIMARY KEY,
    document_version_id bigint NOT NULL REFERENCES document_version(document_version_id),
    observation_id bigint REFERENCES observation(observation_id),
    review_status text NOT NULL CHECK (review_status IN ('approved','rejected','needs_info')),
    reviewer text NOT NULL,
    reason text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS review_decision_document_idx
    ON review_decision(document_version_id, review_status);
CREATE INDEX IF NOT EXISTS review_decision_observation_idx
    ON review_decision(observation_id);

CREATE OR REPLACE VIEW review_queue AS
SELECT d.source_id,
       d.native_id,
       dv.document_version_id,
       dv.public_at,
       dv.filed_at,
       COUNT(o.observation_id) AS observations
FROM document d
JOIN document_version dv USING(document_id)
JOIN observation o USING(document_version_id)
WHERE 'unreviewed_sample' = ANY(o.error_flags)
  AND NOT EXISTS (
      SELECT 1 FROM review_decision rd
      WHERE rd.document_version_id = dv.document_version_id
  )
GROUP BY d.source_id, d.native_id, dv.document_version_id, dv.public_at, dv.filed_at
ORDER BY dv.public_at DESC NULLS LAST;
