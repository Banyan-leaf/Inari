-- M4：管理台配置版本快照（只保存非敏感配置与 prompt 摘要）。

CREATE TABLE IF NOT EXISTS config_snapshots (
    id BIGSERIAL PRIMARY KEY,
    version_hash TEXT NOT NULL,
    payload JSONB NOT NULL,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS config_snapshots_created_idx
    ON config_snapshots (created_at DESC);
