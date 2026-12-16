-- M4：数据库 MCP 配置使用 pgcrypto 加密存储；密钥由应用环境 MCP_SECRET_KEY 提供。
CREATE EXTENSION IF NOT EXISTS pgcrypto;
