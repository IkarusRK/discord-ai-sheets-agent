from __future__ import annotations

import csv
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from discord_ai_sheets.models import AuditEntry, QueryFilter
from discord_ai_sheets.storage.base import SheetStore
from discord_ai_sheets.storage.excel_store import _matches_filter, _parse_number


class GoogleSheetsStore(SheetStore):
    """Adaptador opcional para Google Sheets via Service Account (gspread).

    Requer instalacao dos extras opcionais: `pip install -e .[google]`.
    """

    def __init__(self, spreadsheet_id: str, service_account_file: Path) -> None:
        if not spreadsheet_id:
            raise ValueError("GOOGLE_SHEETS_SPREADSHEET_ID e obrigatorio para STORAGE_BACKEND=google_sheets.")
        if not service_account_file.exists():
            raise FileNotFoundError(
                f"Arquivo de credenciais Google nao encontrado: {service_account_file}"
            )
        try:
            import gspread
        except ImportError as exc:
            raise RuntimeError(
                "Dependencias Google ausentes. Instale com: pip install gspread google-auth"
            ) from exc

        self._client = gspread.service_account(filename=str(service_account_file))
        self._spreadsheet = self._client.open_by_key(spreadsheet_id)

    def _get_worksheet(self, sheet_name: str):
        norm = sheet_name.strip().lower()
        for ws in self._spreadsheet.worksheets():
            if ws.title.lower() == norm:
                return ws
        available = ", ".join(ws.title for ws in self._spreadsheet.worksheets())
        raise ValueError(f"Aba '{sheet_name}' nao encontrada. Abas disponiveis: {available}")

    def list_sheets(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for ws in self._spreadsheet.worksheets():
            values = ws.get_all_values()
            headers = [h.strip() for h in values[0] if h.strip()] if values else []
            result.append(
                {
                    "sheet_name": ws.title,
                    "columns": headers,
                    "row_count": max(len(values) - 1, 0),
                    "read_only": ws.title.lower() == "auditoria",
                }
            )
        return result

    def _read_records(self, sheet_name: str) -> tuple[str, list[str], list[dict[str, Any]]]:
        ws = self._get_worksheet(sheet_name)
        values = ws.get_all_values()
        if not values:
            return ws.title, [], []
        headers = [h.strip() for h in values[0] if h.strip()]
        records = [
            {headers[i]: row[i] if i < len(row) else "" for i in range(len(headers))}
            for row in values[1:]
            if any(cell.strip() for cell in row)
        ]
        return ws.title, headers, records

    def query_rows(
        self,
        sheet_name: str,
        filters: list[QueryFilter] | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        title, headers, records = self._read_records(sheet_name)
        filtered = records
        if filters:
            header_map = {h.lower(): h for h in headers}
            resolved = []
            for flt in filters:
                col = header_map.get(flt.column.lower())
                if not col:
                    raise ValueError(f"Coluna '{flt.column}' nao existe em '{title}'.")
                resolved.append(QueryFilter(column=col, operator=flt.operator, value=flt.value))
            filtered = [r for r in records if all(_matches_filter(r.get(f.column), f) for f in resolved)]
        return {
            "sheet_name": title,
            "columns": headers,
            "total_matched": len(filtered),
            "returned": min(len(filtered), limit),
            "rows": filtered[:limit],
        }

    def aggregate(
        self,
        sheet_name: str,
        metric_column: str,
        operation: str = "sum",
        group_by: str | None = None,
        filters: list[QueryFilter] | None = None,
    ) -> dict[str, Any]:
        query = self.query_rows(sheet_name, filters=filters, limit=10_000)
        headers = query["columns"]
        header_map = {h.lower(): h for h in headers}
        metric_col = header_map.get(metric_column.lower())
        if not metric_col:
            raise ValueError(f"Coluna '{metric_column}' nao encontrada.")
        group_col = header_map.get(group_by.lower()) if group_by else None
        if group_by and not group_col:
            raise ValueError(f"Coluna de agrupamento '{group_by}' nao encontrada.")

        rows = query["rows"]

        def calc(vals: list[float], count: int) -> float | int:
            if operation == "count":
                return count
            if not vals:
                return 0.0
            if operation == "sum":
                return round(sum(vals), 2)
            if operation == "avg":
                return round(sum(vals) / len(vals), 2)
            if operation == "min":
                return round(min(vals), 2)
            if operation == "max":
                return round(max(vals), 2)
            raise ValueError(f"Operacao invalida: {operation}")

        if not group_col:
            nums = [n for r in rows if (n := _parse_number(r.get(metric_col))) is not None]
            return {
                "sheet_name": query["sheet_name"],
                "metric_column": metric_col,
                "operation": operation,
                "matched_rows": len(rows),
                "result": calc(nums, len(rows)),
            }

        groups: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            groups.setdefault(str(row.get(group_col) or "Sem categoria"), []).append(row)
        breakdown = {
            k: calc([n for r in rs if (n := _parse_number(r.get(metric_col))) is not None], len(rs))
            for k, rs in groups.items()
        }
        return {
            "sheet_name": query["sheet_name"],
            "metric_column": metric_col,
            "operation": operation,
            "group_by": group_col,
            "matched_rows": len(rows),
            "breakdown": dict(sorted(breakdown.items(), key=lambda x: x[1], reverse=True)),
        }

    def append_row(self, sheet_name: str, row_data: dict[str, Any]) -> dict[str, Any]:
        ws = self._get_worksheet(sheet_name)
        headers = [h.strip() for h in ws.row_values(1) if h.strip()]
        header_map = {h.lower(): h for h in headers}
        normalized = {}
        for key, val in row_data.items():
            canonical = header_map.get(key.lower())
            if not canonical:
                raise ValueError(f"Coluna desconhecida: {key}")
            normalized[canonical] = val
        values = [normalized.get(h, "") for h in headers]
        ws.append_row(values, value_input_option="USER_ENTERED")
        return {
            "sheet_name": ws.title,
            "inserted_row": dict(zip(headers, values, strict=True)),
        }

    def export_csv(
        self,
        sheet_name: str,
        output_dir: Path,
        filters: list[QueryFilter] | None = None,
        filename_prefix: str = "relatorio",
    ) -> Path:
        result = self.query_rows(sheet_name, filters=filters, limit=10_000)
        output_dir.mkdir(parents=True, exist_ok=True)
        safe_prefix = re.sub(r"[^a-zA-Z0-9_-]+", "_", filename_prefix).strip("_") or "relatorio"
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        path = output_dir / f"{safe_prefix}_{result['sheet_name'].lower()}_{stamp}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=result["columns"], delimiter=";")
            writer.writeheader()
            writer.writerows(result["rows"])
        return path

    def record_audit(self, entry: AuditEntry) -> None:
        try:
            ws = self._get_worksheet("Auditoria")
        except ValueError:
            ws = self._spreadsheet.add_worksheet(title="Auditoria", rows=200, cols=8)
            ws.append_row(
                ["Timestamp_UTC", "User_ID", "Username", "Role", "Canal", "Ferramenta", "Status", "Detalhes"]
            )
        ws.append_row(
            [
                entry.timestamp.isoformat(),
                entry.user_id,
                entry.username,
                entry.access_role.value,
                entry.channel,
                entry.tool_name,
                entry.status,
                entry.detail[:300],
            ]
        )
