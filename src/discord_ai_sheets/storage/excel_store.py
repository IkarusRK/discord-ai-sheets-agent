from __future__ import annotations

import csv
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from discord_ai_sheets.models import AuditEntry, QueryFilter
from discord_ai_sheets.storage.base import SheetStore
from discord_ai_sheets.storage.seed_demo import ensure_demo_workbook


def _parse_number(value: Any) -> float | None:
    """Converte inteiros, floats ou strings monetarias BR/US em float."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    cleaned = value.strip().replace("R$", "").replace(" ", "")
    if not cleaned:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _matches_filter(cell_value: Any, flt: QueryFilter) -> bool:
    op = flt.operator
    target = flt.value

    if op in {"gt", "gte", "lt", "lte"}:
        left_num = _parse_number(cell_value)
        right_num = _parse_number(target)
        if left_num is not None and right_num is not None:
            if op == "gt":
                return left_num > right_num
            if op == "gte":
                return left_num >= right_num
            if op == "lt":
                return left_num < right_num
            return left_num <= right_num
        left_s = "" if cell_value is None else str(cell_value)
        right_s = str(target)
        if op == "gt":
            return left_s > right_s
        if op == "gte":
            return left_s >= right_s
        if op == "lt":
            return left_s < right_s
        return left_s <= right_s

    left_text = "" if cell_value is None else str(cell_value).strip().lower()
    right_text = str(target).strip().lower()

    if op == "contains":
        return right_text in left_text

    left_num = _parse_number(cell_value)
    right_num = _parse_number(target)
    if left_num is not None and right_num is not None:
        return left_num == right_num if op == "eq" else left_num != right_num

    if op == "eq":
        return left_text == right_text
    if op == "neq":
        return left_text != right_text
    return False


class ExcelSheetStore(SheetStore):
    """Backend local baseado em Excel (.xlsx) usando openpyxl com protecao thread-safe."""

    def __init__(self, workbook_path: Path, auto_seed: bool = True) -> None:
        self.workbook_path = Path(workbook_path)
        self._lock = threading.RLock()
        if auto_seed:
            ensure_demo_workbook(self.workbook_path)

    def _resolve_sheet_name(self, wb, requested: str) -> str:
        requested_norm = requested.strip().lower()
        for name in wb.sheetnames:
            if name.lower() == requested_norm:
                return name
        available = ", ".join(wb.sheetnames)
        raise ValueError(f"Aba '{requested}' nao encontrada. Abas disponiveis: {available}")

    def _read_sheet(self, sheet_name: str) -> tuple[str, list[str], list[dict[str, Any]]]:
        with self._lock:
            wb = load_workbook(self.workbook_path, data_only=True)
            try:
                resolved = self._resolve_sheet_name(wb, sheet_name)
                ws = wb[resolved]
                all_rows = list(ws.iter_rows(values_only=True))
                if not all_rows:
                    return resolved, [], []
                headers = [str(col).strip() for col in all_rows[0] if col is not None]
                records: list[dict[str, Any]] = []
                for row in all_rows[1:]:
                    if all(cell is None or str(cell).strip() == "" for cell in row):
                        continue
                    record = {
                        headers[idx]: row[idx] if idx < len(row) else None
                        for idx in range(len(headers))
                    }
                    records.append(record)
                return resolved, headers, records
            finally:
                wb.close()

    @staticmethod
    def _resolve_column(headers: list[str], requested: str) -> str:
        norm = requested.strip().lower()
        for header in headers:
            if header.lower() == norm:
                return header
        raise ValueError(f"Coluna '{requested}' nao existe. Colunas disponiveis: {', '.join(headers)}")

    def _apply_filters(
        self,
        headers: list[str],
        rows: list[dict[str, Any]],
        filters: list[QueryFilter] | None,
    ) -> list[dict[str, Any]]:
        if not filters:
            return rows
        resolved_filters = [
            QueryFilter(
                column=self._resolve_column(headers, flt.column),
                operator=flt.operator,
                value=flt.value,
            )
            for flt in filters
        ]
        return [
            row
            for row in rows
            if all(_matches_filter(row.get(flt.column), flt) for flt in resolved_filters)
        ]

    def list_sheets(self) -> list[dict[str, Any]]:
        with self._lock:
            wb = load_workbook(self.workbook_path, data_only=True)
            try:
                summary: list[dict[str, Any]] = []
                for name in wb.sheetnames:
                    ws = wb[name]
                    rows = list(ws.iter_rows(values_only=True))
                    headers = [str(c).strip() for c in rows[0] if c is not None] if rows else []
                    data_rows = [
                        r for r in rows[1:] if any(cell is not None and str(cell).strip() != "" for cell in r)
                    ]
                    summary.append(
                        {
                            "sheet_name": name,
                            "columns": headers,
                            "row_count": len(data_rows),
                            "read_only": name.lower() == "auditoria",
                        }
                    )
                return summary
            finally:
                wb.close()

    def query_rows(
        self,
        sheet_name: str,
        filters: list[QueryFilter] | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        resolved_sheet, headers, records = self._read_sheet(sheet_name)
        filtered = self._apply_filters(headers, records, filters)
        return {
            "sheet_name": resolved_sheet,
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
        resolved_sheet, headers, records = self._read_sheet(sheet_name)
        metric_col = self._resolve_column(headers, metric_column)
        group_col = self._resolve_column(headers, group_by) if group_by else None
        filtered = self._apply_filters(headers, records, filters)

        def compute(values: list[float], count_rows: int) -> float | int:
            if operation == "count":
                return count_rows
            if not values:
                return 0.0
            if operation == "sum":
                return round(sum(values), 2)
            if operation == "avg":
                return round(sum(values) / len(values), 2)
            if operation == "min":
                return round(min(values), 2)
            if operation == "max":
                return round(max(values), 2)
            raise ValueError(f"Operacao nao suportada: {operation}")

        if group_col is None:
            nums = [n for r in filtered if (n := _parse_number(r.get(metric_col))) is not None]
            return {
                "sheet_name": resolved_sheet,
                "metric_column": metric_col,
                "operation": operation,
                "matched_rows": len(filtered),
                "result": compute(nums, len(filtered)),
            }

        grouped_rows: dict[str, list[dict[str, Any]]] = {}
        for row in filtered:
            key = str(row.get(group_col) or "Sem categoria")
            grouped_rows.setdefault(key, []).append(row)

        breakdown: dict[str, float | int] = {}
        for group_key, rows_in_group in grouped_rows.items():
            nums = [n for r in rows_in_group if (n := _parse_number(r.get(metric_col))) is not None]
            breakdown[group_key] = compute(nums, len(rows_in_group))

        sorted_breakdown = dict(sorted(breakdown.items(), key=lambda item: item[1], reverse=True))
        return {
            "sheet_name": resolved_sheet,
            "metric_column": metric_col,
            "operation": operation,
            "group_by": group_col,
            "matched_rows": len(filtered),
            "breakdown": sorted_breakdown,
        }

    def append_row(self, sheet_name: str, row_data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            wb = load_workbook(self.workbook_path)
            try:
                resolved = self._resolve_sheet_name(wb, sheet_name)
                ws = wb[resolved]
                headers = [str(cell.value).strip() for cell in ws[1] if cell.value is not None]
                if not headers:
                    raise ValueError(f"Aba '{resolved}' nao possui cabecalho.")

                header_map = {h.lower(): h for h in headers}
                normalized_input: dict[str, Any] = {}
                unknown_cols: list[str] = []
                for key, val in row_data.items():
                    canonical = header_map.get(key.strip().lower())
                    if canonical is None:
                        unknown_cols.append(key)
                    else:
                        normalized_input[canonical] = val

                if unknown_cols:
                    raise ValueError(
                        f"Colunas desconhecidas para '{resolved}': {', '.join(unknown_cols)}. "
                        f"Colunas validas: {', '.join(headers)}"
                    )

                # gera proximo ID sequencial se a aba tiver coluna ID
                if "ID" in headers and "ID" not in normalized_input:
                    id_idx = headers.index("ID") + 1
                    existing_ids = [
                        int(n)
                        for r in range(2, ws.max_row + 1)
                        if (n := _parse_number(ws.cell(row=r, column=id_idx).value)) is not None
                    ]
                    normalized_input["ID"] = (max(existing_ids) + 1) if existing_ids else 1

                # preenche Valor_Total automaticamente quando Quantidade e Valor_Unitario vierem preenchidos
                if (
                    "Valor_Total" in headers
                    and "Valor_Total" not in normalized_input
                    and "Quantidade" in normalized_input
                    and "Valor_Unitario" in normalized_input
                ):
                    qty = _parse_number(normalized_input["Quantidade"])
                    unit = _parse_number(normalized_input["Valor_Unitario"])
                    if qty is not None and unit is not None:
                        normalized_input["Valor_Total"] = round(qty * unit, 2)

                if "Data" in headers and "Data" not in normalized_input:
                    normalized_input["Data"] = datetime.now(UTC).strftime("%Y-%m-%d")

                new_row_values = [normalized_input.get(h) for h in headers]
                ws.append(new_row_values)
                row_number = ws.max_row
                wb.save(self.workbook_path)

                return {
                    "sheet_name": resolved,
                    "row_number": row_number,
                    "inserted_row": dict(zip(headers, new_row_values, strict=True)),
                }
            finally:
                wb.close()

    def export_csv(
        self,
        sheet_name: str,
        output_dir: Path,
        filters: list[QueryFilter] | None = None,
        filename_prefix: str = "relatorio",
    ) -> Path:
        resolved_sheet, headers, records = self._read_sheet(sheet_name)
        filtered = self._apply_filters(headers, records, filters)

        output_dir.mkdir(parents=True, exist_ok=True)
        safe_prefix = re.sub(r"[^a-zA-Z0-9_-]+", "_", filename_prefix).strip("_") or "relatorio"
        safe_sheet = re.sub(r"[^a-zA-Z0-9_-]+", "_", resolved_sheet).lower()
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        export_path = output_dir / f"{safe_prefix}_{safe_sheet}_{stamp}.csv"

        with export_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers, delimiter=";")
            writer.writeheader()
            for row in filtered:
                writer.writerow({h: row.get(h, "") for h in headers})

        return export_path

    def record_audit(self, entry: AuditEntry) -> None:
        with self._lock:
            wb = load_workbook(self.workbook_path)
            try:
                if "Auditoria" not in wb.sheetnames:
                    ws = wb.create_sheet(title="Auditoria")
                    ws.append(
                        ["Timestamp_UTC", "User_ID", "Username", "Role", "Canal", "Ferramenta", "Status", "Detalhes"]
                    )
                else:
                    ws = wb["Auditoria"]
                ws.append(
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
                wb.save(self.workbook_path)
            finally:
                wb.close()
