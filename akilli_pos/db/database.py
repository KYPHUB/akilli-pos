"""SQLite bağlantı yönetimi.

Tüm sorgular parametreli (?) yazılır; kullanıcı girdisi hiçbir zaman SQL
metnine eklenmez (SQL enjeksiyonuna karşı temel önlem).
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class Database:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, detect_types=0, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL" if self.path != ":memory:" else "PRAGMA journal_mode = MEMORY")
        self.init_schema()

    def init_schema(self) -> None:
        self.conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        # v1.2 -> v1.3: önceki sürümün veritabanına eksik sütunlar eklenir, veri korunur
        if "discount" not in self._columns("sale_items"):
            self.conn.execute("ALTER TABLE sale_items ADD COLUMN discount REAL NOT NULL DEFAULT 0 CHECK (discount >= 0)")
        if "image_path" not in self._columns("products"):
            self.conn.execute("ALTER TABLE products ADD COLUMN image_path TEXT")
        self.conn.commit()

    def _columns(self, table: str) -> set[str]:
        return {r["name"] for r in self.conn.execute("SELECT name FROM pragma_table_info(?)", (table,))}

    # --- yardımcılar -------------------------------------------------
    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def scalar(self, sql: str, params: tuple | dict = ()):
        row = self.conn.execute(sql, params).fetchone()
        return None if row is None else row[0]

    def execute(self, sql: str, params: tuple | dict = ()) -> int:
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur.lastrowid

    @contextmanager
    def transaction(self):
        """Atomik işlem: hata olursa tüm değişiklikler geri alınır."""
        try:
            self.conn.execute("BEGIN")
            yield self.conn
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def audit(self, user_id: int | None, action: str, detail: str = "") -> None:
        self.conn.execute(
            "INSERT INTO audit_log(user_id, action, detail) VALUES (?, ?, ?)",
            (user_id, action, detail),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
