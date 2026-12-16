-- M4：低置信度图关系的待审核状态。
ALTER TABLE graph_relations
    ADD COLUMN IF NOT EXISTS review_status TEXT NOT NULL DEFAULT 'active'
        CHECK (review_status IN ('active', 'pending', 'approved', 'rejected'));
ALTER TABLE graph_relations
    ADD COLUMN IF NOT EXISTS reviewed_by TEXT;
ALTER TABLE graph_relations
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS graph_relations_review_idx
    ON graph_relations (review_status, scope_type, scope_id);
