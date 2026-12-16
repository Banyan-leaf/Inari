-- M1 收尾：滚动摘要游标、记忆替代关系、持久化后台任务、LLM 用量日志。

ALTER TABLE conversation_summaries
    ADD COLUMN IF NOT EXISTS through_message_id BIGINT;

ALTER TABLE memories
    ADD COLUMN IF NOT EXISTS superseded_by UUID;

ALTER TABLE retrieval_logs
    ADD COLUMN IF NOT EXISTS request_id TEXT;

CREATE TABLE IF NOT EXISTS turn_jobs (
    id BIGSERIAL PRIMARY KEY,
    request_id TEXT,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    user_message_id BIGINT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    assistant_message_id BIGINT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'processing', 'done', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    next_retry_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_message_id, assistant_message_id)
);

CREATE INDEX IF NOT EXISTS turn_jobs_claim_idx
    ON turn_jobs (status, next_retry_at, id);

CREATE INDEX IF NOT EXISTS turn_jobs_scope_idx
    ON turn_jobs (scope_type, scope_id, created_at DESC);

CREATE TABLE IF NOT EXISTS llm_usage_logs (
    id BIGSERIAL PRIMARY KEY,
    request_id TEXT,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    success BOOLEAN NOT NULL DEFAULT TRUE,
    error_type TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS llm_usage_scope_created_idx
    ON llm_usage_logs (scope_type, scope_id, created_at DESC);

CREATE INDEX IF NOT EXISTS llm_usage_request_idx
    ON llm_usage_logs (request_id);
