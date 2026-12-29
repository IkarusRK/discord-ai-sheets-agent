from __future__ import annotations

import json
import threading
from pathlib import Path

from discord_ai_sheets.models import AuditEntry
from discord_ai_sheets.storage.base import SheetStore


class AuditLogger:
    """Registra todas as acoes do agente em JSONL estruturado e na aba Auditoria."""

    def __init__(self, log_path: Path, store: SheetStore | None = None) -> None:
        self.log_path = Path(log_path)
        self.store = store
        self._lock = threading.RLock()

    def log(self, entry: AuditEntry) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        line = entry.model_dump_json()
        with self._lock:
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
            if self.store is not None:
                self.store.record_audit(entry)

    def recent_entries(self, limit: int = 10) -> list[AuditEntry]:
        if not self.log_path.exists():
            return []
        with self._lock:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()
        entries: list[AuditEntry] = []
        for raw in lines[-limit:]:
            if not raw.strip():
                continue
            entries.append(AuditEntry.model_validate(json.loads(raw)))
        return list(reversed(entries))
