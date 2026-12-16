-- M2：图记忆真相源与 Neo4j outbox。
-- PG 保存实体、关系、记忆-实体证据与 outbox；Neo4j 是可重建的派生视图。

CREATE TABLE IF NOT EXISTS graph_entities (
    id UUID PRIMARY KEY,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('Person', 'Group', 'Topic', 'Project', 'Event')),
    name TEXT NOT NULL,
    normalized_key TEXT NOT NULL,
    aliases TEXT[] NOT NULL DEFAULT '{}',
    alias_keys TEXT[] NOT NULL DEFAULT '{}',
    properties JSONB NOT NULL DEFAULT '{}'::jsonb,
    confidence REAL NOT NULL DEFAULT 0.8 CHECK (confidence >= 0 AND confidence <= 1),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (scope_type, scope_id, entity_type, normalized_key)
);

CREATE INDEX IF NOT EXISTS graph_entities_scope_idx
    ON graph_entities (scope_type, scope_id, entity_type);
CREATE INDEX IF NOT EXISTS graph_entities_alias_keys_gin
    ON graph_entities USING gin (alias_keys);

CREATE TABLE IF NOT EXISTS memory_entities (
    memory_id UUID NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    entity_id UUID NOT NULL REFERENCES graph_entities(id) ON DELETE CASCADE,
    confidence REAL NOT NULL DEFAULT 0.8 CHECK (confidence >= 0 AND confidence <= 1),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (memory_id, entity_id)
);

CREATE INDEX IF NOT EXISTS memory_entities_entity_idx ON memory_entities (entity_id);

CREATE TABLE IF NOT EXISTS graph_relations (
    id UUID PRIMARY KEY,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    source_entity_id UUID NOT NULL REFERENCES graph_entities(id) ON DELETE CASCADE,
    target_entity_id UUID NOT NULL REFERENCES graph_entities(id) ON DELETE CASCADE,
    relation_type TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0.7 CHECK (confidence >= 0 AND confidence <= 1),
    source_memory_id UUID REFERENCES memories(id) ON DELETE SET NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    valid_from TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_to TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (scope_type, scope_id, source_entity_id, target_entity_id, relation_type)
);

CREATE INDEX IF NOT EXISTS graph_relations_scope_idx
    ON graph_relations (scope_type, scope_id, is_active);
CREATE INDEX IF NOT EXISTS graph_relations_source_memory_idx
    ON graph_relations (source_memory_id);

CREATE TABLE IF NOT EXISTS graph_outbox (
    id BIGSERIAL PRIMARY KEY,
    memory_id UUID NOT NULL UNIQUE REFERENCES memories(id) ON DELETE CASCADE,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'done', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    next_retry_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS graph_outbox_claim_idx
    ON graph_outbox (status, next_retry_at, id);
CREATE INDEX IF NOT EXISTS graph_outbox_scope_idx
    ON graph_outbox (scope_type, scope_id);
