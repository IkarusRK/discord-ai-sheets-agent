from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)

DEMO_SHEETS: dict[str, tuple[list[str], list[list[object]]]] = {
    "Vendas": (
        ["ID", "Data", "Cliente", "Regiao", "Produto", "Quantidade", "Valor_Unitario", "Valor_Total", "Status"],
        [
            [1001, "2026-10-02", "Construtora Horizonte", "Nordeste", "Licenca ERP Cloud", 5, 890.00, 4450.00, "Pago"],
            [1002, "2026-10-05", "Rede FarmaBahia", "Nordeste", "Modulo Automacao Fiscal", 2, 1950.00, 3900.00, "Pago"],
            [1003, "2026-10-09", "Logistica Atlantica", "Sudeste", "Suite BI Corporativo", 3, 2400.00, 7200.00, "Pago"],
            [1004, "2026-10-14", "Industria MetalSul", "Sul", "Licenca ERP Cloud", 10, 850.00, 8500.00, "Pendente"],
            [1005, "2026-11-03", "Grupo Solaris Energia", "Nordeste", "Agente IA Atendimento", 1, 5200.00, 5200.00, "Pago"],
            [1006, "2026-11-11", "Varejo Express SP", "Sudeste", "Modulo Automacao Fiscal", 4, 1950.00, 7800.00, "Pago"],
            [1007, "2026-11-19", "Clinica Vida Plena", "Nordeste", "Licenca ERP Cloud", 3, 890.00, 2670.00, "Pago"],
            [1008, "2026-11-26", "Transportes Cerrado", "Centro-Oeste", "Suite BI Corporativo", 2, 2400.00, 4800.00, "Pendente"],
            [1009, "2026-12-04", "AgroTech Bahia", "Nordeste", "Agente IA Atendimento", 2, 5200.00, 10400.00, "Pago"],
            [1010, "2026-12-12", "TechParts Curitiba", "Sul", "Licenca ERP Cloud", 6, 890.00, 5340.00, "Pago"],
        ],
    ),
    "Despesas": (
        ["ID", "Data", "Categoria", "Fornecedor", "Centro_Custo", "Valor", "Status"],
        [
            [2001, "2026-10-01", "Infraestrutura Cloud", "AWS Brasil", "Engenharia", 3420.50, "Pago"],
            [2002, "2026-10-10", "Licencas Software", "GitHub Enterprise", "Engenharia", 1180.00, "Pago"],
            [2003, "2026-10-20", "Marketing Digital", "Meta Ads", "Comercial", 2650.00, "Pago"],
            [2004, "2026-11-01", "Infraestrutura Cloud", "AWS Brasil", "Engenharia", 3690.00, "Pago"],
            [2005, "2026-11-15", "Telecom e Internet", "Vivo Empresas", "Operacoes", 640.00, "Pago"],
            [2006, "2026-12-01", "Infraestrutura Cloud", "AWS Brasil", "Engenharia", 3810.75, "Aberto"],
            [2007, "2026-12-08", "Treinamento Equipe", "Alura Corp", "Engenharia", 1490.00, "Pago"],
        ],
    ),
    "Estoque": (
        ["SKU", "Item", "Categoria", "Quantidade", "Estoque_Minimo", "Custo_Unitario", "Fornecedor"],
        [
            ["HW-001", "Leitor Codigo de Barras USB", "Hardware", 18, 10, 215.00, "Distribuidora Alfa"],
            ["HW-002", "Impressora Termica 80mm", "Hardware", 4, 8, 690.00, "TechPrint Ltda"],
            ["HW-003", "Notebook Corporativo i7", "Equipamento", 6, 5, 4200.00, "Dell Empresas"],
            ["HW-004", "Headset Noise Cancelling", "Periferico", 3, 10, 320.00, "AudioPro BR"],
            ["HW-005", "Switch Gigabit 24 Portas", "Rede", 9, 4, 1150.00, "NetCore Brasil"],
        ],
    ),
    "Auditoria": (
        ["Timestamp_UTC", "User_ID", "Username", "Role", "Canal", "Ferramenta", "Status", "Detalhes"],
        [],
    ),
}


def ensure_demo_workbook(workbook_path: Path, force: bool = False) -> Path:
    """Cria a planilha empresarial ficticia de demonstracao caso ainda nao exista."""
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    if workbook_path.exists() and not force:
        return workbook_path

    wb = Workbook()
    default_ws = wb.active
    first = True

    for sheet_name, (headers, rows) in DEMO_SHEETS.items():
        if first and default_ws is not None:
            ws = default_ws
            ws.title = sheet_name
            first = False
        else:
            ws = wb.create_sheet(title=sheet_name)

        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for row in rows:
            ws.append(row)

        ws.freeze_panes = "A2"
        for col_idx, header in enumerate(headers, start=1):
            col_letter = get_column_letter(col_idx)
            lengths = [len(str(header))] + [
                len(str(ws.cell(row=r, column=col_idx).value or ""))
                for r in range(2, ws.max_row + 1)
            ]
            max_len = max(lengths)
            ws.column_dimensions[col_letter].width = min(max_len + 4, 34)

    wb.save(workbook_path)
    return workbook_path
