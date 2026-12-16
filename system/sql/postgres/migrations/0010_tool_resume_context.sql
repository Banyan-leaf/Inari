-- M3 P1：审批通过后自动续跑原始请求所需的上下文。

ALTER TABLE tool_approvals
    ADD COLUMN IF NOT EXISTS request_text TEXT;

ALTER TABLE tool_approvals
    ADD COLUMN IF NOT EXISTS request_is_admin BOOLEAN NOT NULL DEFAULT FALSE;
