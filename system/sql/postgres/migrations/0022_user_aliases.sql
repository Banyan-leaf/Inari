-- 用户别名注册表：把群昵称、QQ 昵称之外的常用称呼映射到 QQ 用户 ID。
-- 别名解析用于检索前扩展查询，并把候选身份注入对话上下文。
CREATE TABLE IF NOT EXISTS user_aliases (
    id BIGSERIAL PRIMARY KEY,
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    subject_user_id TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    confidence REAL NOT NULL DEFAULT 0.9,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT user_aliases_confidence_check CHECK (confidence >= 0 AND confidence <= 1),
    CONSTRAINT user_aliases_unique UNIQUE (normalized_alias, subject_user_id)
);

CREATE INDEX IF NOT EXISTS user_aliases_alias_idx
    ON user_aliases (normalized_alias)
    WHERE is_active;

CREATE INDEX IF NOT EXISTS user_aliases_subject_idx
    ON user_aliases (subject_user_id, is_active);
