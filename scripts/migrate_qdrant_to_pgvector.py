"""
Qdrant → pgvector 迁移脚本

将 Qdrant 中的 markdown_vault 记忆和 markdown_vault_entities 实体
迁移到 Mem0 Server 使用的 pgvector 数据库。

使用方式:
    # 在 Docker 容器内执行（推荐）
    docker exec mem0-dev-mem0-1 python /app/scripts/migrate_qdrant_to_pgvector.py

    # 或在本地执行（需要安装 qdrant-client 和 psycopg）
    python scripts/migrate_qdrant_to_pgvector.py
"""

import json
import logging
import os
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# 配置
QDRANT_HOST = os.getenv("QDRANT_HOST", "host.docker.internal")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
PG_HOST = os.getenv("POSTGRES_HOST", "postgres")
PG_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
PG_DB = os.getenv("POSTGRES_DB", "postgres")
PG_USER = os.getenv("POSTGRES_USER", "postgres")
PG_PASSWORD = os.getenv("POSTGRES_PASSWORD", "mem0local2024")

# 集合名映射
SOURCE_COLLECTION = "markdown_vault"
TARGET_COLLECTION = "memories"
SOURCE_ENTITIES_COLLECTION = "markdown_vault_entities"
TARGET_ENTITIES_COLLECTION = "memories_entities"

BATCH_SIZE = 100


def convert_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """将 Qdrant payload 转换为 Mem0 Server 格式"""
    new_payload = {}

    # 核心字段
    if "data" in payload:
        new_payload["data"] = payload["data"]
    elif "text" in payload:
        new_payload["data"] = payload["text"]

    if "hash" in payload:
        new_payload["hash"] = payload["hash"]

    # 用户/智能体/运行 ID
    for key in ["user_id", "agent_id", "run_id"]:
        if key in payload and payload[key] is not None:
            new_payload[key] = str(payload[key]) if payload[key] != "None" else None

    # 时间字段转换
    if "createdAt" in payload:
        new_payload["created_at"] = payload["createdAt"]
    elif "created_at" in payload:
        new_payload["created_at"] = payload["created_at"]

    if "updatedAt" in payload:
        new_payload["updated_at"] = payload["updatedAt"]
    elif "updated_at" in payload:
        new_payload["updated_at"] = payload["updated_at"]

    # 角色字段转换
    if "attributed_to" in payload:
        new_payload["role"] = payload["attributed_to"]
    elif "role" in payload:
        new_payload["role"] = payload["role"]

    # BM25 字段
    if "text_lemmatized" in payload:
        new_payload["text_lemmatized"] = payload["text_lemmatized"]
    elif "textLemmatized" in payload:
        new_payload["text_lemmatized"] = payload["textLemmatized"]

    # 分类
    if "categories" in payload:
        new_payload["categories"] = payload["categories"]

    # 过滤掉 None 值
    return {k: v for k, v in new_payload.items() if v is not None}


def convert_entity_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """将 Qdrant 实体 payload 转换为 Mem0 Server 格式"""
    new_payload = {}

    if "data" in payload:
        new_payload["data"] = payload["data"]

    if "entityType" in payload:
        new_payload["entity_type"] = payload["entityType"]

    if "linked_memory_ids" in payload:
        new_payload["linked_memory_ids"] = payload["linked_memory_ids"]

    # 用户/智能体/运行 ID
    for key in ["user_id", "agent_id", "run_id"]:
        if key in payload and payload[key] is not None:
            new_payload[key] = str(payload[key]) if payload[key] != "None" else None

    return {k: v for k, v in new_payload.items() if v is not None}


def ensure_pg_table(cursor, pg_conn, table_name: str, embedding_dims: int = 1024):
    """确保 pgvector 表存在"""
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id UUID PRIMARY KEY,
            vector vector({embedding_dims}),
            payload JSONB
        )
    """)
    cursor.execute(f"""
        CREATE INDEX IF NOT EXISTS {table_name}_hnsw_idx
        ON {table_name} USING hnsw (vector vector_cosine_ops)
    """)
    pg_conn.commit()
    logger.info(f"表 {table_name} 已就绪")


def migrate_collection(
    qdrant_client,
    pg_conn,
    source_collection: str,
    target_collection: str,
    convert_fn,
    embedding_dims: int = 1024,
):
    """迁移单个集合"""
    cursor = pg_conn.cursor()

    # 确保目标表存在
    ensure_pg_table(cursor, pg_conn, target_collection, embedding_dims)

    # 获取源集合信息
    try:
        info = qdrant_client.get_collection(source_collection)
        total_points = info.points_count
        logger.info(f"源集合 {source_collection}: {total_points} 条记录")
    except Exception as e:
        logger.warning(f"源集合 {source_collection} 不存在或无法访问: {e}")
        return 0

    # 滚动读取并迁移
    migrated = 0
    skipped = 0
    offset = None

    while True:
        try:
            result = qdrant_client.scroll(
                collection_name=source_collection,
                limit=BATCH_SIZE,
                offset=offset,
                with_payload=True,
                with_vectors=True,
            )
        except Exception as e:
            logger.error(f"读取 Qdrant 失败: {e}")
            break

        points, next_offset = result
        if not points:
            break

        for point in points:
            try:
                # 转换 payload
                new_payload = convert_fn(point.payload or {})

                # 跳过没有数据的记录
                if "data" not in new_payload and "memory" not in new_payload:
                    skipped += 1
                    continue

                # 插入 pgvector
                cursor.execute(
                    f"""
                    INSERT INTO {target_collection} (id, vector, payload)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        vector = EXCLUDED.vector,
                        payload = EXCLUDED.payload
                    """,
                    (
                        str(point.id),
                        point.vector,
                        json.dumps(new_payload, ensure_ascii=False),
                    ),
                )
                migrated += 1

            except Exception as e:
                logger.error(f"迁移记录 {point.id} 失败: {e}")
                skipped += 1

        pg_conn.commit()
        logger.info(f"已迁移 {migrated}/{total_points} 条，跳过 {skipped} 条")

        if next_offset is None:
            break
        offset = next_offset

    cursor.close()
    return migrated


def main():
    logger.info("=" * 60)
    logger.info("Qdrant → pgvector 迁移脚本")
    logger.info("=" * 60)

    # 连接 Qdrant
    try:
        from qdrant_client import QdrantClient

        qdrant = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
        logger.info(f"已连接 Qdrant: {QDRANT_HOST}:{QDRANT_PORT}")
    except Exception as e:
        logger.error(f"无法连接 Qdrant: {e}")
        sys.exit(1)

    # 连接 PostgreSQL
    try:
        import psycopg

        pg_conn = psycopg.connect(
            host=PG_HOST,
            port=PG_PORT,
            dbname=PG_DB,
            user=PG_USER,
            password=PG_PASSWORD,
        )
        logger.info(f"已连接 PostgreSQL: {PG_HOST}:{PG_PORT}/{PG_DB}")
    except Exception as e:
        logger.error(f"无法连接 PostgreSQL: {e}")
        sys.exit(1)

    # 迁移记忆
    logger.info("\n--- 迁移记忆 ---")
    memories_count = migrate_collection(
        qdrant, pg_conn, SOURCE_COLLECTION, TARGET_COLLECTION, convert_payload
    )

    # 迁移实体
    logger.info("\n--- 迁移实体 ---")
    entities_count = migrate_collection(
        qdrant, pg_conn, SOURCE_ENTITIES_COLLECTION, TARGET_ENTITIES_COLLECTION, convert_entity_payload
    )

    # 统计
    cursor = pg_conn.cursor()
    cursor.execute(f"SELECT COUNT(*) FROM {TARGET_COLLECTION}")
    total_memories = cursor.fetchone()[0]
    cursor.execute(f"SELECT COUNT(*) FROM {TARGET_ENTITIES_COLLECTION}")
    total_entities = cursor.fetchone()[0]
    cursor.close()

    logger.info("\n" + "=" * 60)
    logger.info("迁移完成!")
    logger.info(f"  记忆: 迁移 {memories_count} 条，总计 {total_memories} 条")
    logger.info(f"  实体: 迁移 {entities_count} 个，总计 {total_entities} 个")
    logger.info("=" * 60)

    pg_conn.close()


if __name__ == "__main__":
    main()
