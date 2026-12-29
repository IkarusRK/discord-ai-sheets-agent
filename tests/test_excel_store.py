from __future__ import annotations

from pathlib import Path

import pytest

from discord_ai_sheets.models import QueryFilter
from discord_ai_sheets.storage.excel_store import ExcelSheetStore


def test_list_sheets_returns_seeded_tabs(temp_store: ExcelSheetStore) -> None:
    sheets = temp_store.list_sheets()
    names = [s["sheet_name"] for s in sheets]
    assert names == ["Vendas", "Despesas", "Estoque", "Auditoria"]
    vendas = next(s for s in sheets if s["sheet_name"] == "Vendas")
    assert vendas["row_count"] == 10
    assert "Valor_Total" in vendas["columns"]


def test_query_rows_filters_and_case_insensitive(temp_store: ExcelSheetStore) -> None:
    res = temp_store.query_rows(
        sheet_name="vendas",
        filters=[
            QueryFilter(column="regiao", operator="eq", value="nordeste"),
            QueryFilter(column="Valor_Total", operator="gte", value=5000),
        ],
    )
    assert res["sheet_name"] == "Vendas"
    assert res["total_matched"] == 2
    clientes = {r["Cliente"] for r in res["rows"]}
    assert clientes == {"Grupo Solaris Energia", "AgroTech Bahia"}


def test_aggregate_sum_grouped_by_region(temp_store: ExcelSheetStore) -> None:
    agg = temp_store.aggregate(
        sheet_name="Vendas",
        metric_column="Valor_Total",
        operation="sum",
        group_by="Regiao",
    )
    assert agg["matched_rows"] == 10
    assert agg["breakdown"]["Nordeste"] == 26620.0
    assert agg["breakdown"]["Sudeste"] == 15000.0
    assert agg["breakdown"]["Sul"] == 13840.0
    assert agg["breakdown"]["Centro-Oeste"] == 4800.0


def test_append_row_auto_computes_id_and_total(temp_store: ExcelSheetStore) -> None:
    inserted = temp_store.append_row(
        sheet_name="Vendas",
        row_data={
            "Cliente": "Nova Tech BA",
            "Regiao": "Nordeste",
            "Produto": "Licenca ERP Cloud",
            "Quantidade": 3,
            "Valor_Unitario": 1000.0,
            "Status": "Pago",
        },
    )
    row = inserted["inserted_row"]
    assert row["ID"] == 1011
    assert row["Valor_Total"] == 3000.0
    assert row["Data"] is not None

    refreshed = temp_store.query_rows("Vendas", filters=[QueryFilter(column="ID", operator="eq", value=1011)])
    assert refreshed["total_matched"] == 1
    assert refreshed["rows"][0]["Cliente"] == "Nova Tech BA"


def test_append_row_rejects_unknown_column(temp_store: ExcelSheetStore) -> None:
    with pytest.raises(ValueError, match="Colunas desconhecidas"):
        temp_store.append_row("Vendas", {"Coluna_Invalida": 123})


def test_export_csv_generates_utf8_file(temp_store: ExcelSheetStore, tmp_path: Path) -> None:
    export_dir = tmp_path / "exports"
    csv_path = temp_store.export_csv(
        sheet_name="Vendas",
        output_dir=export_dir,
        filters=[QueryFilter(column="Status", operator="eq", value="Pendente")],
        filename_prefix="pendentes",
    )
    assert csv_path.exists()
    content = csv_path.read_text(encoding="utf-8-sig")
    lines = [line for line in content.splitlines() if line.strip()]
    assert len(lines) == 3  # header + 2 pendentes
    assert "Industria MetalSul" in content
    assert "Transportes Cerrado" in content
