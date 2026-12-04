-- 0900 add language and region to discovery leads for worldwide coverage.

ALTER TABLE discovery_lead ADD COLUMN IF NOT EXISTS language text;
ALTER TABLE discovery_lead ADD COLUMN IF NOT EXISTS region text;

CREATE INDEX IF NOT EXISTS discovery_lead_language_idx ON discovery_lead(language);
