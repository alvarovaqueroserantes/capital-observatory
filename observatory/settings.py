"""Per-source operator settings (a small key/value store).

Settings tune bounded parameters such as collection depth. They are deliberately
inert: writing one never activates a source and collects nothing. Read them where
a bounded operation needs a default (for example the N-PORT refresh).
"""

from __future__ import annotations

from .storage import connect


class SettingError(ValueError):
    """Raised when a setting request is malformed."""


def set_value(source_id: str, key: str, value) -> dict:
    if not source_id or not str(source_id).strip():
        raise SettingError("source_id is required")
    if not key or not str(key).strip():
        raise SettingError("key is required")
    text = str(value).strip()
    if not text:
        raise SettingError("value is required")
    with connect() as conn:
        conn.execute(
            """INSERT INTO source_setting(source_id, key, value, updated_at)
               VALUES (%s, %s, %s, now())
               ON CONFLICT (source_id, key)
               DO UPDATE SET value = EXCLUDED.value, updated_at = now()""",
            (str(source_id).strip(), str(key).strip(), text),
        )
    return {"source_id": str(source_id).strip(), "key": str(key).strip(), "value": text}


def get_value(source_id: str, key: str, default=None):
    with connect() as conn:
        row = conn.execute(
            "SELECT value FROM source_setting WHERE source_id=%s AND key=%s",
            (str(source_id), str(key)),
        ).fetchone()
    return row[0] if row else default


def all_values(source_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT key, value, updated_at FROM source_setting
               WHERE source_id=%s ORDER BY key""",
            (str(source_id),),
        ).fetchall()
    return [{"key": row[0], "value": row[1], "updated_at": row[2]} for row in rows]
