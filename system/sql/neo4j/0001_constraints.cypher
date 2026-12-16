// M0 基础约束；跨群隔离由 group_id 参与唯一键，实体关系在 M2 迁移。
CREATE CONSTRAINT entity_id_unique IF NOT EXISTS
FOR (e:Entity) REQUIRE e.id IS UNIQUE;

CREATE CONSTRAINT memory_id_unique IF NOT EXISTS
FOR (m:Memory) REQUIRE m.id IS UNIQUE;

CREATE INDEX entity_group_name IF NOT EXISTS
FOR (e:Entity) ON (e.group_id, e.name);
