-- M1：保存模型思考内容（reasoning_content）。
-- messages：助手回复时的思考过程。
-- memories：抽取该条记忆时模型输出的思考过程。

ALTER TABLE messages ADD COLUMN IF NOT EXISTS reasoning_content TEXT;
ALTER TABLE memories ADD COLUMN IF NOT EXISTS reasoning_content TEXT;
