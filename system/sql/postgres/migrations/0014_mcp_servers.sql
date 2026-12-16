-- M4：管理台可维护的外部 MCP server 配置。
-- config 保存完整 server 配置（其中 env/headers 可能包含密钥），API 返回时必须脱敏。

CREATE TABLE IF NOT EXISTS mcp_servers (
    name TEXT PRIMARY KEY,
    config JSONB NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
