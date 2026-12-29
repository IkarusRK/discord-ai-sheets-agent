from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import ValidationError

from discord_ai_sheets.audit import AuditLogger
from discord_ai_sheets.bot.permissions import RBACPolicy
from discord_ai_sheets.models import (
    AggregateMetricsInput,
    AppendRowInput,
    AuditEntry,
    ExportReportInput,
    QuerySheetInput,
    ToolCall,
    ToolExecutionResult,
    UserContext,
)
from discord_ai_sheets.storage.base import SheetStore

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_sheets",
            "description": "Lista todas as abas disponiveis na planilha, com nomes das colunas e quantidade de registros.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_sheet",
            "description": "Consulta linhas de uma aba aplicando filtros opcionais por coluna (eq, neq, contains, gt, gte, lt, lte).",
            "parameters": {
                "type": "object",
                "properties": {
                    "sheet_name": {"type": "string", "description": "Nome da aba (ex.: Vendas, Despesas, Estoque)"},
                    "filters": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "column": {"type": "string"},
                                "operator": {
                                    "type": "string",
                                    "enum": ["eq", "neq", "contains", "gt", "gte", "lt", "lte"],
                                },
                                "value": {"type": ["string", "number"]},
                            },
                            "required": ["column", "operator", "value"],
                        },
                    },
                    "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 20},
                },
                "required": ["sheet_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "aggregate_metrics",
            "description": "Agrega uma coluna numerica (sum, avg, min, max, count), com agrupamento opcional por outra coluna.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sheet_name": {"type": "string"},
                    "metric_column": {"type": "string"},
                    "operation": {"type": "string", "enum": ["sum", "avg", "min", "max", "count"]},
                    "group_by": {"type": "string"},
                    "filters": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "column": {"type": "string"},
                                "operator": {
                                    "type": "string",
                                    "enum": ["eq", "neq", "contains", "gt", "gte", "lt", "lte"],
                                },
                                "value": {"type": ["string", "number"]},
                            },
                            "required": ["column", "operator", "value"],
                        },
                    },
                },
                "required": ["sheet_name", "metric_column"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "export_report",
            "description": "Exporta o resultado filtrado de uma aba para arquivo CSV pronto para envio no Discord. Exige papel analyst ou admin.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sheet_name": {"type": "string"},
                    "filters": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "column": {"type": "string"},
                                "operator": {
                                    "type": "string",
                                    "enum": ["eq", "neq", "contains", "gt", "gte", "lt", "lte"],
                                },
                                "value": {"type": ["string", "number"]},
                            },
                            "required": ["column", "operator", "value"],
                        },
                    },
                    "filename_prefix": {"type": "string", "default": "relatorio"},
                },
                "required": ["sheet_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "append_row",
            "description": "Adiciona uma nova linha validada a uma aba da planilha. Operacao de escrita restrita ao papel admin.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sheet_name": {"type": "string"},
                    "row_data": {
                        "type": "object",
                        "description": "Pares coluna -> valor correspondentes ao cabecalho da aba.",
                    },
                },
                "required": ["sheet_name", "row_data"],
            },
        },
    },
]


class ToolExecutor:
    """Executa ferramentas com validacao Pydantic, RBAC e trilha de auditoria."""

    def __init__(
        self,
        store: SheetStore,
        rbac: RBACPolicy,
        audit: AuditLogger,
        export_dir: Path,
    ) -> None:
        self.store = store
        self.rbac = rbac
        self.audit = audit
        self.export_dir = Path(export_dir)

    def execute(self, tool_call: ToolCall, user: UserContext) -> ToolExecutionResult:
        allowed, reason = self.rbac.can_execute(user.access_role, tool_call.name)
        if not allowed:
            self.audit.log(
                AuditEntry(
                    user_id=user.user_id,
                    username=user.username,
                    access_role=user.access_role,
                    channel=user.channel,
                    tool_name=tool_call.name,
                    arguments=tool_call.arguments,
                    status="denied",
                    detail=reason,
                )
            )
            return ToolExecutionResult(
                tool_name=tool_call.name,
                success=False,
                error=reason,
                denied_by_rbac=True,
            )

        try:
            data = self._dispatch(tool_call.name, tool_call.arguments)
            detail = self._summarize_result(tool_call.name, data)
            self.audit.log(
                AuditEntry(
                    user_id=user.user_id,
                    username=user.username,
                    access_role=user.access_role,
                    channel=user.channel,
                    tool_name=tool_call.name,
                    arguments=tool_call.arguments,
                    status="success",
                    detail=detail,
                )
            )
            return ToolExecutionResult(tool_name=tool_call.name, success=True, data=data)
        except (ValidationError, ValueError, KeyError) as exc:
            error_msg = str(exc)
            self.audit.log(
                AuditEntry(
                    user_id=user.user_id,
                    username=user.username,
                    access_role=user.access_role,
                    channel=user.channel,
                    tool_name=tool_call.name,
                    arguments=tool_call.arguments,
                    status="error",
                    detail=error_msg,
                )
            )
            return ToolExecutionResult(tool_name=tool_call.name, success=False, error=error_msg)

    def _dispatch(self, name: str, arguments: dict[str, Any]) -> Any:
        if name == "list_sheets":
            return {"sheets": self.store.list_sheets()}

        if name == "query_sheet":
            payload = QuerySheetInput.model_validate(arguments)
            return self.store.query_rows(
                sheet_name=payload.sheet_name,
                filters=payload.filters,
                limit=payload.limit,
            )

        if name == "aggregate_metrics":
            payload = AggregateMetricsInput.model_validate(arguments)
            return self.store.aggregate(
                sheet_name=payload.sheet_name,
                metric_column=payload.metric_column,
                operation=payload.operation,
                group_by=payload.group_by,
                filters=payload.filters,
            )

        if name == "export_report":
            payload = ExportReportInput.model_validate(arguments)
            export_path = self.store.export_csv(
                sheet_name=payload.sheet_name,
                output_dir=self.export_dir,
                filters=payload.filters,
                filename_prefix=payload.filename_prefix,
            )
            return {
                "sheet_name": payload.sheet_name,
                "exported_file": str(export_path),
                "filename": export_path.name,
            }

        if name == "append_row":
            payload = AppendRowInput.model_validate(arguments)
            return self.store.append_row(
                sheet_name=payload.sheet_name,
                row_data=payload.row_data,
            )

        raise ValueError(f"Ferramenta desconhecida: '{name}'.")

    @staticmethod
    def _summarize_result(tool_name: str, data: Any) -> str:
        if not isinstance(data, dict):
            return f"{tool_name} executada com sucesso."
        if tool_name == "list_sheets":
            return f"{len(data.get('sheets', []))} abas listadas."
        if tool_name == "query_sheet":
            return f"{data.get('sheet_name')}: {data.get('total_matched', 0)} linhas encontradas."
        if tool_name == "aggregate_metrics":
            return f"{data.get('sheet_name')}.{data.get('metric_column')} ({data.get('operation')})."
        if tool_name == "export_report":
            return f"CSV exportado: {data.get('filename')}."
        if tool_name == "append_row":
            return f"Linha {data.get('row_number')} inserida em {data.get('sheet_name')}."
        return "OK"
