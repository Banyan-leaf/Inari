"""实体名称归一化：NFKC + 小写 + 去掉空白与标点。"""

from __future__ import annotations

import re
import unicodedata

_SEPARATORS = re.compile(r"[\s\W_]+", re.UNICODE)


def normalize_entity_name(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).strip().lower()
    return _SEPARATORS.sub("", normalized)
