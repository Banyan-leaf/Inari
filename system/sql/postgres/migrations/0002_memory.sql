-- M1：消息、记忆、会话摘要与检索日志。
-- 记忆正文同时支持 pgvector 语义检索与 pg_trgm 关键词检索。

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS messages (
    id BIGSERIAL PRIMARY KEY,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    source_msg_id BIGINT,
    token_count INTEGER,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS messages_scope_created_idx
    ON messages (scope_type, scope_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS memories (
    id UUID PRIMARY KEY,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    subject_user_id TEXT,
    kind TEXT NOT NULL DEFAULT 'fact',
    content TEXT NOT NULL,
    embedding vector,
    embedding_model TEXT,
    embedding_dim INTEGER,
    importance REAL NOT NULL DEFAULT 0.5 CHECK (importance >= 0 AND importance <= 1),
    confidence REAL NOT NULL DEFAULT 0.5 CHECK (confidence >= 0 AND confidence <= 1),
    source_message_ids BIGINT[] NOT NULL DEFAULT '{}',
    valid_from TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_to TIMESTAMPTZ,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS memories_scope_active_idx
    ON memories (scope_type, scope_id, is_active);

CREATE INDEX IF NOT EXISTS memories_content_trgm_idx
    ON memories USING gin (content gin_trgm_ops);

-- M1 暂不固定 embedding 维度；按 embedder 维度过滤，后续模型定型后再加 HNSW 索引。
CREATE INDEX IF NOT EXISTS memories_embedding_dim_idx
    ON memories (scope_type, scope_id, embedding_dim)
    WHERE is_active AND embedding IS NOT NULL;

CREATE TABLE IF NOT EXISTS conversation_summaries (
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (scope_type, scope_id)
);

CREATE TABLE IF NOT EXISTS retrieval_logs (
    id BIGSERIAL PRIMARY KEY,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    query_text TEXT NOT NULL,
    memory_ids UUID[] NOT NULL DEFAULT '{}',
    scores JSONB NOT NULL DEFAULT '{}'::jsonb,
    injected_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS retrieval_logs_scope_created_idx
    ON retrieval_logs (scope_type, scope_id, created_at DESC);
