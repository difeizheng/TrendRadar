# coding=utf-8
"""翻译缓存管理器 — 避免重复翻译相同文本，节省 AI token"""

import hashlib
import sqlite3
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple


class TranslationCache:
    """基于 SQLite 的翻译缓存，key 为原文 MD5，TTL 可配置"""

    def __init__(self, cache_dir: str = "output", ttl_days: int = 7, enabled: bool = True):
        self.enabled = enabled
        self.ttl_days = ttl_days
        self._db_path = Path(cache_dir) / "translation_cache.db"
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: Optional[sqlite3.Connection] = None
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self._db_path))
            self._conn.execute("PRAGMA journal_mode=WAL")
        return self._conn

    def _init_db(self) -> None:
        conn = self._get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS translations (
                cache_key TEXT PRIMARY KEY,
                original_text TEXT NOT NULL,
                translated_text TEXT NOT NULL,
                created_at REAL NOT NULL
            )
        """)
        conn.commit()

    @staticmethod
    def _make_key(text: str) -> str:
        return hashlib.md5(text.encode("utf-8")).hexdigest()

    def get_cached(self, texts: List[str]) -> Dict[int, str]:
        """批量查询缓存，返回 {index: translated_text}"""
        if not texts or not self.enabled:
            return {}

        keys = [self._make_key(t) for t in texts]
        placeholders = ",".join("?" * len(keys))
        conn = self._get_conn()
        cursor = conn.execute(
            f"SELECT cache_key, translated_text FROM translations WHERE cache_key IN ({placeholders})",
            keys,
        )
        key_to_text = {k: t for k, t in zip(keys, texts)}
        result = {}
        cutoff = time.time() - self.ttl_days * 86400
        for row in cursor:
            cache_key, translated = row
            orig_text = key_to_text.get(cache_key)
            if orig_text is not None:
                idx = texts.index(orig_text)
                result[idx] = translated
        return result

    def save(self, text: str, translated: str) -> None:
        if not self.enabled:
            return
        key = self._make_key(text)
        conn = self._get_conn()
        conn.execute(
            "INSERT OR REPLACE INTO translations (cache_key, original_text, translated_text, created_at) VALUES (?, ?, ?, ?)",
            (key, text, translated, time.time()),
        )
        conn.commit()

    def cleanup_expired(self) -> int:
        if not self.enabled:
            return 0
        cutoff = time.time() - self.ttl_days * 86400
        conn = self._get_conn()
        cursor = conn.execute("DELETE FROM translations WHERE created_at < ?", (cutoff,))
        conn.commit()
        return cursor.rowcount

    def get_stats(self) -> Dict[str, int]:
        if not self.enabled:
            return {"total": 0}
        conn = self._get_conn()
        row = conn.execute("SELECT COUNT(*) FROM translations").fetchone()
        return {"total": row[0] if row else 0}

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None
