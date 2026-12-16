-- M3 P1：审批过期状态与决策审计支持。

ALTER TABLE tool_approvals
    DROP CONSTRAINT IF EXISTS tool_approvals_status_check;

ALTER TABLE tool_approvals
    ADD CONSTRAINT tool_approvals_status_check
    CHECK (status IN ('pending', 'approved', 'denied', 'consumed', 'expired'));
