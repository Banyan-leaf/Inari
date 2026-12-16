-- M1 P1：BGE-M3 1024 维向量的 HNSW 表达式索引。
-- 无固定维度的 vector 列通过 (embedding::vector(1024)) 表达式匹配查询。

CREATE INDEX IF NOT EXISTS memories_embedding_1024_hnsw_idx
    ON memories USING hnsw ((embedding::vector(1024)) vector_cosine_ops)
    WITH (m = 16, ef_construction = 64)
    WHERE is_active AND embedding IS NOT NULL AND embedding_dim = 1024;
