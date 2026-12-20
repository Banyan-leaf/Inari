#!/usr/bin/env python3
# Inari · M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要
# 文件：system/scripts/eval_m4.py
# 版本：随 Inari 仓库统一管理
# 依赖：argparse, asyncio, asyncpg, datetime, json, neo4j, os, pathlib, shared.db_settings, shared.neo4j_settings, subprocess, sys
# 联动：无直接导入方
# 层级：L4 — 辅助脚本
"""M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要。"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

import asyncpg
from neo4j import AsyncGraphDatabase

SYSTEM_ROOT = Path(__file__).resolve().parents[1]
if str(SYSTEM_ROOT) not in sys.path:
    sys.path.insert(0, str(SYSTEM_ROOT))

from shared.db_settings import PostgresSettings  # noqa: E402
from shared.neo4j_settings import Neo4jSettings  # noqa: E402

REQUIRED_TABLES = {
    "messages",
    "memories",
    "conversation_summaries",
    "retrieval_logs",
    "llm_usage_logs",
    "turn_jobs",
    "graph_entities",
    "graph_relations",
    "graph_relation_evidence",
    "graph_outbox",
    "graph_extract_jobs",
    "tool_approvals",
    "tool_audit_logs",
    "admin_audit_logs",
    "tool_settings",
    "config_snapshots",
    "mcp_servers",
    "mcp_server_status",
    "mcp_tools",
    "tool_policies",
}
REQUIRED_NEO4J_INDEXES = {
    "entity_id_unique",
    "memory_id_unique",
    "entity_scope_name",
    "entity_scope_type",
    "entity_user_id",
    "memory_scope",
}


# ============================================================================
# 1. 主要实现
# ============================================================================
async def check_postgres() -> dict:
    """check_postgres：实现M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要对应逻辑。

    Returns:
        dict。
    """
    settings = PostgresSettings.from_env()
    pool = await asyncpg.create_pool(**settings.connect_kwargs(), min_size=1, max_size=2)
    try:
        migration_rows = await pool.fetch(
            "SELECT version FROM schema_migrations ORDER BY version"
        )
        extensions = {
            str(row["extname"]): str(row["extversion"])
            for row in await pool.fetch("SELECT extname, extversion FROM pg_extension")
        }
        table_rows = await pool.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
        tables = {str(row["tablename"]) for row in table_rows}
        hnsw_exists = await pool.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_indexes WHERE indexname = $1)",
            "memories_embedding_1024_hnsw_idx",
        )
        preload = await pool.fetchval(
            "SELECT current_setting('shared_preload_libraries', true)"
        )
        stats_view = await pool.fetchval("SELECT to_regclass('public.pg_stat_statements')")
        stats_rows = 0
        if stats_view:
            stats_rows = int(await pool.fetchval("SELECT count(*) FROM pg_stat_statements"))
        counts = await pool.fetchrow(
            """
            SELECT
                (SELECT count(*) FROM memories WHERE is_active) AS active_memories,
                (SELECT count(*) FROM messages) AS messages,
                (SELECT count(*) FROM graph_entities) AS graph_entities,
                (SELECT count(*) FROM graph_relations WHERE is_active) AS active_graph_relations,
                (SELECT count(*) FROM tool_audit_logs) AS tool_audit_logs,
                (SELECT count(*) FROM admin_audit_logs) AS admin_audit_logs
            """
        )
        return {
            "ok": True,
            "migrations": [str(row["version"]) for row in migration_rows],
            "pgcrypto": "pgcrypto" in extensions,
            "latest_migration": str(migration_rows[-1]["version"]) if migration_rows else None,
            "extensions": extensions,
            "missing_tables": sorted(REQUIRED_TABLES - tables),
            "hnsw_index": bool(hnsw_exists),
            "preload_libraries": preload or "",
            "pg_stat_statements": bool(stats_view),
            "pg_stat_statements_rows": stats_rows,
            "counts": (
                {str(key): value for key, value in counts.items()}
                if counts is not None
                else {}
            ),
        }
    finally:
        await pool.close()


async def check_neo4j() -> dict:
    """check_neo4j：实现M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要对应逻辑。

    Returns:
        dict。
    """
    settings = Neo4jSettings.from_env()
    if settings is None:
        return {"ok": False, "error": "NEO4J_PASSWORD is not configured"}
    driver = AsyncGraphDatabase.driver(
        settings.uri, auth=(settings.user, settings.password)
    )
    try:
        await driver.verify_connectivity()
        async with driver.session(database="neo4j") as session:
            version_result = await session.run("RETURN apoc.version() AS version")
            version_record = await version_result.single()
            apoc_version = str(version_record["version"]) if version_record else None

            indexes_result = await session.run(
                "SHOW INDEXES YIELD name, state RETURN name, state"
            )
            indexes = {
                str(record["name"]): str(record["state"])
                async for record in indexes_result
            }
            constraints_result = await session.run("SHOW CONSTRAINTS YIELD name RETURN name")
            constraints = {
                str(record["name"]) async for record in constraints_result
            }
        missing_indexes = sorted(REQUIRED_NEO4J_INDEXES - set(indexes))
        return {
            "ok": apoc_version is not None and not missing_indexes,
            "apoc_version": apoc_version,
            "indexes": indexes,
            "constraints": sorted(constraints),
            "missing_indexes": missing_indexes,
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": type(exc).__name__}
    finally:
        await driver.close()


def load_memory_report(path: Path) -> dict:
    """load_memory_report：实现M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要对应逻辑。

    Args:
        path: 参数。（Path）

    Returns:
        dict。
    """
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"available": False, "path": str(path)}
    summary_keys = (
        "rag_avg_score",
        "baseline_avg_score",
        "rag_avg_prompt_tokens",
        "baseline_avg_prompt_tokens",
        "prompt_token_reduction_pct",
        "quality_ok",
        "leaked_out_of_scope",
        "elapsed_seconds",
    )
    return {
        "available": True,
        "path": str(path),
        "summary": {key: report.get(key) for key in summary_keys},
    }


def run_test_suite(test_db: str) -> dict:
    """run_test_suite：实现M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要对应逻辑。

    Args:
        test_db: 参数。（str）

    Returns:
        dict。
    """
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SYSTEM_ROOT)
    env["POSTGRES_DB"] = test_db
    env["TEST_POSTGRES_DB"] = test_db
    env["PYTHONUNBUFFERED"] = "1"
    ensure = subprocess.run(
        [sys.executable, str(SYSTEM_ROOT / "scripts" / "ensure_test_db.py")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if ensure.returncode != 0:
        return {
            "ok": False,
            "stage": "ensure_test_db",
            "returncode": ensure.returncode,
            "tail": (ensure.stdout + ensure.stderr)[-2000:],
        }
    results: dict[str, dict] = {}
    for name in ("unit", "integration"):
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                f"system/tests/{name}",
                "-p",
                "test_*.py",
                "-v",
            ],
            cwd=str(SYSTEM_ROOT.parent),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        results[name] = {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "tail": (completed.stdout + completed.stderr)[-2000:],
        }
    return {"ok": all(item["ok"] for item in results.values()), "suites": results}


def parse_args() -> argparse.Namespace:
    """parse_args：实现M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要对应逻辑。

    Returns:
        argparse.Namespace。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        default=os.getenv("ADMIN_ACCEPTANCE_REPORT_PATH", "/shared/m4_acceptance_report.json"),
    )
    parser.add_argument("--run-tests", action="store_true", help="运行完整 unit/integration 测试套件")
    parser.add_argument(
        "--test-db",
        default=os.getenv("TEST_POSTGRES_DB", "inari_test"),
        help="测试套件使用的独立数据库",
    )
    parser.add_argument(
        "--memory-report",
        default=os.getenv("ADMIN_EVAL_REPORT_PATH", "/shared/memory_eval_report.json"),
    )
    return parser.parse_args()


async def async_main(args: argparse.Namespace) -> dict:
    """async_main：实现M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要对应逻辑。

    Args:
        args: 参数。（argparse.Namespace）

    Returns:
        dict。
    """
    pg = await check_postgres()
    neo = await check_neo4j()
    memory = load_memory_report(Path(args.memory_report))
    tests = run_test_suite(args.test_db) if args.run_tests else None
    overall = bool(
        pg.get("ok")
        and not pg.get("missing_tables")
        and pg.get("hnsw_index")
        and pg.get("pg_stat_statements")
        and pg.get("pgcrypto")
        and neo.get("ok")
        and (tests is None or tests.get("ok"))
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_ok": overall,
        "postgres": pg,
        "neo4j": neo,
        "memory_eval": memory,
        "tests": tests,
    }


def main() -> int:
    """main：实现M4 验收评测：环境/迁移/插件检查 + 可选测试套件回归 + 记忆评测摘要对应逻辑。

    Returns:
        int。
    """
    args = parse_args()
    report = asyncio.run(async_main(args))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"M4 acceptance report written: {output}")
    print(f"overall_ok={report['overall_ok']}")
    print(f"postgres_ok={report['postgres'].get('ok')} neo4j_ok={report['neo4j'].get('ok')}")
    if report.get("tests"):
        for name, item in report["tests"].get("suites", {}).items():
            print(f"tests.{name}_ok={item.get('ok')}")
    return 0 if report["overall_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
