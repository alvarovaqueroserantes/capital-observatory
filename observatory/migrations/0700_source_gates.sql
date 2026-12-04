-- 0700 auditable per-source gate decisions (G1..G6). Recording a decision
-- never activates a source: activation stays a separate, explicit action.

CREATE TABLE IF NOT EXISTS source_gate_decision (
    decision_id bigserial PRIMARY KEY,
    source_id text NOT NULL REFERENCES source_registry(source_id),
    gate text NOT NULL CHECK (gate IN ('G1','G2','G3','G4','G5','G6')),
    status text NOT NULL CHECK (status IN ('pass','fail','pending')),
    evidence text NOT NULL,
    reviewer text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS source_gate_decision_source_idx
    ON source_gate_decision(source_id, gate, decided_at DESC);
