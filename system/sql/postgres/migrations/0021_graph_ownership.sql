-- 阶段四：图谱实体/关系按用户归属；NULL 表示群共享。
-- 旧数据按 memory_entities / graph_relation_evidence 的唯一主体回填；
-- 混合主体或没有可判定归属的旧数据保持 NULL（共享），需要人工复核。

ALTER TABLE graph_entities
    ADD COLUMN IF NOT EXISTS subject_user_id TEXT;

ALTER TABLE graph_relations
    ADD COLUMN IF NOT EXISTS subject_user_id TEXT;

-- 实体唯一键加入 subject_user_id；NULLS NOT DISTINCT 保证共享实体唯一。
DO $$
DECLARE
    constraint_name TEXT;
BEGIN
    SELECT conname INTO constraint_name
    FROM pg_constraint
    WHERE conrelid = 'graph_entities'::regclass
      AND contype = 'u'
      AND pg_get_constraintdef(oid) LIKE '%normalized_key%';
    IF constraint_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE graph_entities DROP CONSTRAINT %I', constraint_name);
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS graph_entities_subject_unique_idx
    ON graph_entities
    (scope_type, scope_id, entity_type, normalized_key, subject_user_id)
    NULLS NOT DISTINCT;

-- 回填：仅当实体的所有已关联记忆都属于同一用户时才判定为该用户。
UPDATE graph_entities e
SET subject_user_id = sub.subject_user_id
FROM (
    SELECT me.entity_id, MIN(m.subject_user_id) AS subject_user_id
    FROM memory_entities me
    JOIN memories m ON m.id = me.memory_id
    WHERE m.subject_user_id IS NOT NULL
    GROUP BY me.entity_id
    HAVING COUNT(DISTINCT m.subject_user_id) = 1
) sub
WHERE e.id = sub.entity_id
  AND e.subject_user_id IS NULL;

-- 回填：关系依据其证据记忆的唯一主体判定。
UPDATE graph_relations r
SET subject_user_id = sub.subject_user_id
FROM (
    SELECT ev.relation_id, MIN(m.subject_user_id) AS subject_user_id
    FROM graph_relation_evidence ev
    JOIN memories m ON m.id = ev.memory_id
    WHERE m.subject_user_id IS NOT NULL
    GROUP BY ev.relation_id
    HAVING COUNT(DISTINCT m.subject_user_id) = 1
) sub
WHERE r.id = sub.relation_id
  AND r.subject_user_id IS NULL;

CREATE INDEX IF NOT EXISTS graph_entities_subject_idx
    ON graph_entities (scope_type, scope_id, subject_user_id, is_active);

CREATE INDEX IF NOT EXISTS graph_relations_subject_idx
    ON graph_relations (scope_type, scope_id, subject_user_id, is_active);
