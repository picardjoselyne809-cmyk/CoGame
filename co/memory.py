"""Per-agent, per-task, per-run memory with explicit source provenance."""
import json
from typing import Any

from co.evidence import require


class AgentMemory:
    def __init__(self, store):
        self.store = store
        with self.store.connection() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS agent_memory (
                id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                run_id TEXT NOT NULL,
                memory_type TEXT NOT NULL,
                body TEXT NOT NULL,
                source_ids TEXT NOT NULL,
                temporal_status TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )''')

    def remember(self, agent_id: str, task_id: str, run_id: str, memory_type: str,
                 body: dict[str, Any], source_ids: list[str], *, temporal_status='accepted') -> str:
        require(temporal_status == 'accepted', '时间不安全的资料不能写入智能体记忆')
        require(all(isinstance(value, str) and value for value in (agent_id, task_id, run_id, memory_type)),
                '记忆命名空间无效')
        key = f'{agent_id}:{task_id}:{run_id}:{memory_type}:{json.dumps(body, sort_keys=True, ensure_ascii=False)}'
        import hashlib
        memory_id = hashlib.sha256(key.encode()).hexdigest()
        with self.store.connection() as conn:
            conn.execute('''INSERT OR REPLACE INTO agent_memory
                (id,agent_id,task_id,run_id,memory_type,body,source_ids,temporal_status)
                VALUES (?,?,?,?,?,?,?,?)''',
                (memory_id, agent_id, task_id, run_id, memory_type,
                 json.dumps(body, ensure_ascii=False), json.dumps(source_ids, ensure_ascii=False), temporal_status))
        return memory_id

    def read(self, agent_id: str, task_id: str, run_id: str) -> list[dict[str, Any]]:
        with self.store.connection() as conn:
            rows = conn.execute('''SELECT id,memory_type,body,source_ids,temporal_status,created_at
                FROM agent_memory WHERE agent_id=? AND task_id=? AND run_id=? ORDER BY created_at,id''',
                (agent_id, task_id, run_id)).fetchall()
        return [dict(id=row[0], memory_type=row[1], body=json.loads(row[2]),
                     source_ids=json.loads(row[3]), temporal_status=row[4], created_at=row[5]) for row in rows]
