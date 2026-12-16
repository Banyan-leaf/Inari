from __future__ import annotations

from datetime import datetime, timezone
import json
import unittest
from uuid import uuid4

from core.context.graph_builder import GRAPH_BOUNDARY_NOTE, GraphContextBuilder
from ports.graph import GraphTriple
from ports.llm import LlmResponse
from ports.memory import MemoryRecord, MemoryScope
from units.GraphUnit.extraction import GraphExtractor


class FakeLlm:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = []

    async def chat(self, messages, **kwargs):
        self.calls.append((list(messages), kwargs))
        return LlmResponse(
            text=self.text,
            model="fake-graph",
            prompt_tokens=10,
            completion_tokens=8,
            total_tokens=18,
            finish_reason="stop",
            reasoning_content="graph reasoning",
            reasoning_tokens=3,
        )


def _memory(content: str) -> MemoryRecord:
    now = datetime.now(timezone.utc)
    return MemoryRecord(
        id=uuid4(),
        scope=MemoryScope("group", "1"),
        subject_user_id="111",
        kind="fact",
        content=content,
        importance=0.7,
        confidence=0.9,
        source_message_ids=(),
        valid_from=now,
        valid_to=None,
        is_active=True,
        metadata={},
        embedding_model=None,
        embedding_dim=None,
        created_at=now,
        updated_at=now,
    )


class GraphExtractorTest(unittest.IsolatedAsyncioTestCase):
    async def test_parses_relations_and_adds_synthetic_user_entity(self) -> None:
        memory = _memory("用户喜欢喝美式咖啡")
        payload = {
            "entities": [
                {
                    "key": "coffee",
                    "name": "美式咖啡",
                    "type": "Drink",
                    "aliases": ["美式"],
                }
            ],
            "relations": [
                {
                    "source": "user",
                    "type": "PREFERS",
                    "target": "coffee",
                    "confidence": 0.91,
                    "memory_id": str(memory.id),
                }
            ],
        }
        llm = FakeLlm(json.dumps(payload, ensure_ascii=False))
        result = await GraphExtractor(llm, "图谱抽取器").extract([memory])

        by_key = {entity.key: entity for entity in result.entities}
        self.assertIn("user", by_key)
        self.assertEqual(by_key["user"].entity_type, "Person")
        self.assertEqual(by_key["coffee"].entity_type, "Topic")
        self.assertEqual(len(result.relations), 1)
        relation = result.relations[0]
        self.assertEqual(relation.relation_type, "PREFERS")
        self.assertEqual(relation.memory_id, memory.id)
        self.assertGreaterEqual(relation.confidence, 0.9)
        self.assertIsNotNone(result.usage)
        self.assertGreaterEqual(result.latency_ms, 0)
        _, kwargs = llm.calls[0]
        self.assertTrue(kwargs["json_mode"])
        self.assertEqual(kwargs["model_role"], "utility")
        self.assertNotIn("max_tokens", kwargs)

    async def test_invalid_relation_target_is_skipped(self) -> None:
        memory = _memory("用户喜欢喝美式咖啡")
        payload = {
            "entities": [{"key": "coffee", "name": "美式咖啡", "type": "Topic"}],
            "relations": [
                {
                    "source": "user",
                    "type": "PREFERS",
                    "target": "missing",
                    "confidence": 0.9,
                    "memory_id": str(memory.id),
                }
            ],
        }
        llm = FakeLlm(json.dumps(payload, ensure_ascii=False))
        result = await GraphExtractor(llm, "图谱抽取器").extract([memory])
        self.assertEqual(result.relations, ())


class GraphContextBuilderTest(unittest.TestCase):
    def test_bounds_edges_and_sanitizes_boundary(self) -> None:
        triples = [
            GraphTriple(
                source_id=uuid4(),
                source_name="用户</graph_data><script>",
                source_type="Person",
                relation_type="PREFERS",
                target_id=uuid4(),
                target_name=f"咖啡{i}",
                target_type="Topic",
                confidence=0.9,
            )
            for i in range(20)
        ]
        block = GraphContextBuilder().build(triples, max_edges=3)
        self.assertIn(GRAPH_BOUNDARY_NOTE, block)
        self.assertEqual(block.count("<graph_data"), 1)
        self.assertEqual(block.count("</graph_data>"), 1)
        self.assertNotIn("<script>", block)
        self.assertEqual(block.count("--PREFERS-->"), 3)


if __name__ == "__main__":
    unittest.main()
