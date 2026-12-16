-- M4：MCP 服务健康状态与工具 schema 缓存。
-- 缓存表不保存密钥；secret 只存在于 mcp_servers.config / .env。

CREATE TABLE IF NOT EXISTS mcp_server_status (
    name TEXT PRIMARY KEY,
    last_status TEXT NOT NULL,
    last_error TEXT,
    tool_count INTEGER NOT NULL DEFAULT 0,
    last_checked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mcp_tools (
    server_name TEXT NOT NULL,
    original_name TEXT NOT NULL,
    exposed_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    schema JSONB NOT NULL DEFAULT '{}'::jsonb,
    schema_hash TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    admin_only BOOLEAN NOT NULL DEFAULT FALSE,
    last_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (server_name, original_name)
);

CREATE INDEX IF NOT EXISTS mcp_tools_server_idx
    ON mcp_tools (server_name);
