-- M3：工具审批与审计。

CREATE TABLE IF NOT EXISTS tool_approvals (
    id UUID PRIMARY KEY,
    request_id TEXT,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    arguments_hash TEXT NOT NULL,
    arguments_preview TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'denied', 'consumed')),
    decided_by_user_id TEXT,
    decided_at TIMESTAMPTZ,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS tool_approvals_lookup_idx
    ON tool_approvals (scope_type, scope_id, user_id, tool_name, arguments_hash, status);
CREATE INDEX IF NOT EXISTS tool_approvals_status_idx
    ON tool_approvals (status, expires_at);

CREATE TABLE IF NOT EXISTS tool_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    request_id TEXT,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('group', 'private')),
    scope_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    arguments_hash TEXT NOT NULL,
    arguments_preview TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    approval_id UUID REFERENCES tool_approvals(id) ON DELETE SET NULL,
    error_type TEXT,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    result_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS tool_audit_logs_request_idx
    ON tool_audit_logs (request_id);
CREATE INDEX IF NOT EXISTS tool_audit_logs_scope_idx
    ON tool_audit_logs (scope_type, scope_id, created_at DESC);
