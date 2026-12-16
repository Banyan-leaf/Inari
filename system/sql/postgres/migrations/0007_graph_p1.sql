-- M2 P1：关系多记忆证据，以及独立的图抽取任务队列。

CREATE TABLE IF NOT EXISTS graph_relation_evidence (
    relation_id UUID NOT NULL REFERENCES graph_relations(id) ON DELETE CASCADE,
    memory_id UUID NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    confidence REAL NOT NULL DEFAULT 0.7 CHECK (confidence >= 0 AND confidence <= 1),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (relation_id, memory_id)
);

CREATE INDEX IF NOT EXISTS graph_relation_evidence_memory_idx
    ON graph_relation_evidence (memory_id);

INSERT INTO graph_relation_evidence
    (relation_id, memory_id, confidence, is_active)
SELECT id, source_memory_id, confidence, is_active
FROM graph_relations
WHERE source_memory_id IS NOT NULL
ON CONFLICT (relation_id, memory_id) DO NOTHING;

UPDATE graph_relations r
SET is_active = COALESCE((
    SELECT bool_or(e.is_active AND m.is_active)
    FROM graph_relation_evidence e
    JOIN memories m ON m.id = e.memory_id
    WHERE e.relation_id = r.id
), FALSE);

CREATE TABLE IF NOT EXISTS graph_extract_jobs (
    id BIGSERIAL PRIMARY KEY,
    memory_id UUID NOT NULL UNIQUE REFERENCES memories(id) ON DELETE CASCADE,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    request_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'done', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    next_retry_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS graph_extract_jobs_claim_idx
    ON graph_extract_jobs (status, next_retry_at, id);
CREATE INDEX IF NOT EXISTS graph_extract_jobs_scope_idx
    ON graph_extract_jobs (scope_type, scope_id);
