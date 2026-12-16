ALTER TABLE tool_approvals
    ADD COLUMN IF NOT EXISTS confirmation_code TEXT;
