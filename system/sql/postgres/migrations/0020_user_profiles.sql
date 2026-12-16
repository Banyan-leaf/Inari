-- 群聊身份档案：QQ 号是身份键，昵称/群名片仅用于展示。
CREATE TABLE IF NOT EXISTS user_profiles (
    platform TEXT NOT NULL DEFAULT 'qq',
    user_id TEXT NOT NULL,
    nickname TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (platform, user_id)
);

CREATE TABLE IF NOT EXISTS group_member_profiles (
    group_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    card TEXT,
    nickname TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (group_id, user_id)
);
