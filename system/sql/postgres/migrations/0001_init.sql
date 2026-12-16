-- M0：确认 PG 中的 pgvector 扩展可用；业务表在 M1 迁移中创建。
CREATE EXTENSION IF NOT EXISTS vector;
