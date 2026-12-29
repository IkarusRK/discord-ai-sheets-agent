from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from discord_ai_sheets.models import AuditEntry, QueryFilter


class SheetStore(ABC):
    """Contrato abstrato para backends de planilhas empresariais."""

    @abstractmethod
    def list_sheets(self) -> list[dict[str, Any]]:
        """Retorna abas disponiveis com suas colunas e contagem de linhas."""

    @abstractmethod
    def query_rows(
        self,
        sheet_name: str,
        filters: list[QueryFilter] | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Consulta linhas filtradas de uma aba especifica."""

    @abstractmethod
    def aggregate(
        self,
        sheet_name: str,
        metric_column: str,
        operation: str = "sum",
        group_by: str | None = None,
        filters: list[QueryFilter] | None = None,
    ) -> dict[str, Any]:
        """Calcula metricas agregadas (sum, avg, min, max, count), com agrupamento opcional."""

    @abstractmethod
    def append_row(self, sheet_name: str, row_data: dict[str, Any]) -> dict[str, Any]:
        """Insere uma nova linha validada contra o cabecalho da aba."""

    @abstractmethod
    def export_csv(
        self,
        sheet_name: str,
        output_dir: Path,
        filters: list[QueryFilter] | None = None,
        filename_prefix: str = "relatorio",
    ) -> Path:
        """Exporta o recorte filtrado da planilha para CSV UTF-8."""

    @abstractmethod
    def record_audit(self, entry: AuditEntry) -> None:
        """Grava o evento na aba de auditoria da planilha, quando suportado."""
