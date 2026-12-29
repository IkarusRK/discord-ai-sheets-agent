from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class AccessRole(StrEnum):
    """Hierarquia de papeis RBAC mapeados a partir dos cargos do Discord."""

    VIEWER = "viewer"
    ANALYST = "analyst"
    ADMIN = "admin"


class UserContext(BaseModel):
    """Identidade do usuario que disparou uma solicitacao ao agente."""

    user_id: str = Field(min_length=1, description="Discord user ID ou identificador CLI")
    username: str = Field(min_length=1, description="Nome visivel do usuario")
    discord_roles: list[str] = Field(default_factory=list)
    access_role: AccessRole = AccessRole.VIEWER
    channel: str = Field(default="cli")


class QueryFilter(BaseModel):
    """Filtro estruturado aplicado em consultas de planilha."""

    column: str = Field(min_length=1)
    operator: Literal["eq", "neq", "contains", "gt", "gte", "lt", "lte"] = "eq"
    value: str | int | float


class QuerySheetInput(BaseModel):
    sheet_name: str = Field(min_length=1, description="Nome da aba (ex.: Vendas, Despesas, Estoque)")
    filters: list[QueryFilter] = Field(default_factory=list)
    limit: int = Field(default=20, ge=1, le=200)


class AggregateMetricsInput(BaseModel):
    sheet_name: str = Field(min_length=1)
    metric_column: str = Field(min_length=1, description="Coluna numerica para agregacao")
    operation: Literal["sum", "avg", "min", "max", "count"] = "sum"
    group_by: str | None = Field(default=None, description="Coluna opcional de agrupamento")
    filters: list[QueryFilter] = Field(default_factory=list)


class AppendRowInput(BaseModel):
    sheet_name: str = Field(min_length=1)
    row_data: dict[str, Any] = Field(min_length=1)

    @field_validator("sheet_name")
    @classmethod
    def block_audit_manual_writes(cls, value: str) -> str:
        if value.strip().lower() == "auditoria":
            raise ValueError("A aba 'Auditoria' e somente-leitura e gerenciada automaticamente.")
        return value.strip()


class ExportReportInput(BaseModel):
    sheet_name: str = Field(min_length=1)
    filters: list[QueryFilter] = Field(default_factory=list)
    filename_prefix: str = Field(default="relatorio", min_length=1, max_length=40)


class ToolCall(BaseModel):
    """Chamada de ferramenta solicitada pelo modelo de LLM."""

    id: str = Field(default="call_1")
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolExecutionResult(BaseModel):
    """Resultado padronizado da execucao de uma ferramenta."""

    tool_name: str
    success: bool
    data: Any = None
    error: str | None = None
    denied_by_rbac: bool = False


class AuditEntry(BaseModel):
    """Registro imutavel de auditoria para governanca empresarial."""

    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    user_id: str
    username: str
    access_role: AccessRole
    channel: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: Literal["success", "denied", "error"]
    detail: str = ""


class AgentResponse(BaseModel):
    """Resposta consolidada do agente pronta para Discord ou CLI."""

    answer: str
    tool_calls_executed: list[ToolExecutionResult] = Field(default_factory=list)
    exported_files: list[str] = Field(default_factory=list)
    provider: str = "demo"
