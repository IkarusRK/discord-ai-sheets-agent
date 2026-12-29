from __future__ import annotations

from discord_ai_sheets.audit import AuditLogger
from discord_ai_sheets.models import AccessRole, AuditEntry
from discord_ai_sheets.storage.excel_store import ExcelSheetStore


def test_audit_logger_writes_jsonl_and_workbook_tab(
    audit_logger: AuditLogger,
    temp_store: ExcelSheetStore,
) -> None:
    audit_logger.log(
        AuditEntry(
            user_id="300",
            username="daniel.admin",
            access_role=AccessRole.ADMIN,
            channel="diretoria",
            tool_name="append_row",
            arguments={"sheet_name": "Vendas"},
            status="success",
            detail="Linha 12 inserida.",
        )
    )

    recent = audit_logger.recent_entries(limit=5)
    assert len(recent) == 1
    assert recent[0].tool_name == "append_row"
    assert recent[0].status == "success"

    audit_tab = temp_store.query_rows("Auditoria")
    assert audit_tab["total_matched"] == 1
    assert audit_tab["rows"][0]["Username"] == "daniel.admin"
    assert audit_tab["rows"][0]["Ferramenta"] == "append_row"
