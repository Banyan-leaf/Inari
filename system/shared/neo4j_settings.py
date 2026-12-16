"""Neo4j 连接配置；密码字段不进 repr。"""

from __future__ import annotations

from dataclasses import dataclass, field
import os


@dataclass(frozen=True, slots=True)
class Neo4jSettings:
    uri: str
    user: str
    password: str = field(repr=False)

    @classmethod
    def from_env(cls) -> "Neo4jSettings | None":
        password = os.getenv("NEO4J_PASSWORD", "").strip()
        if not password:
            return None
        uri = os.getenv("NEO4J_URI", "bolt://neo4j:7687").strip() or "bolt://neo4j:7687"
        user = os.getenv("NEO4J_USER", "neo4j").strip() or "neo4j"
        return cls(uri=uri, user=user, password=password)
