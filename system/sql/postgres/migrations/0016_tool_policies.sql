-- M4：scope 级工具策略。deny 优先；global/group/private/user 四层。

CREATE TABLE IF NOT EXISTS tool_policies (
    scope_type TEXT NOT NULL CHECK (scope_type IN ('global', 'group', 'private', 'user')),
    scope_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('allow', 'deny')),
    require_approval BOOLEAN,
    rate_limit_per_minute INTEGER CHECK (rate_limit_per_minute >= 0),
    updated_by TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (scope_type, scope_id, tool_name)
);
