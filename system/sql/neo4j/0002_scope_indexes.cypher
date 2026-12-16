// M2：scope 隔离查询所需的约束与索引；运行期 Neo4jGraphStore.ensure_schema 也会幂等创建。
CREATE CONSTRAINT entity_id_unique IF NOT EXISTS
FOR (e:Entity) REQUIRE e.id IS UNIQUE;

CREATE CONSTRAINT memory_id_unique IF NOT EXISTS
FOR (m:Memory) REQUIRE m.id IS UNIQUE;

CREATE INDEX entity_scope_name IF NOT EXISTS
FOR (e:Entity) ON (e.scope, e.name);

CREATE INDEX entity_scope_type IF NOT EXISTS
FOR (e:Entity) ON (e.scope, e.entity_type);

CREATE INDEX entity_user_id IF NOT EXISTS
FOR (e:Entity) ON (e.user_id);

CREATE INDEX memory_scope IF NOT EXISTS
FOR (m:Memory) ON (m.scope);
