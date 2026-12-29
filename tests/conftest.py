from __future__ import annotations

from pathlib import Path

import pytest

from discord_ai_sheets.audit import AuditLogger
from discord_ai_sheets.bot.permissions import RBACPolicy
from discord_ai_sheets.models import AccessRole, UserContext
from discord_ai_sheets.storage.excel_store import ExcelSheetStore


@pytest.fixture()
def temp_store(tmp_path: Path) -> ExcelSheetStore:
    workbook_path = tmp_path / "demo_test.xlsx"
    return ExcelSheetStore(workbook_path=workbook_path, auto_seed=True)


@pytest.fixture()
def rbac_policy() -> RBACPolicy:
    return RBACPolicy(
        admin_roles={"Admin", "Diretoria"},
        analyst_roles={"Analista", "Comercial"},
    )


@pytest.fixture()
def audit_logger(tmp_path: Path, temp_store: ExcelSheetStore) -> AuditLogger:
    return AuditLogger(log_path=tmp_path / "audit.jsonl", store=temp_store)


@pytest.fixture()
def viewer_user() -> UserContext:
    return UserContext(
        user_id="100",
        username="joao.viewer",
        discord_roles=["Equipe"],
        access_role=AccessRole.VIEWER,
        channel="financeiro",
    )


@pytest.fixture()
def analyst_user() -> UserContext:
    return UserContext(
        user_id="200",
        username="maria.analista",
        discord_roles=["Analista"],
        access_role=AccessRole.ANALYST,
        channel="financeiro",
    )


@pytest.fixture()
def admin_user() -> UserContext:
    return UserContext(
        user_id="300",
        username="daniel.admin",
        discord_roles=["Diretoria"],
        access_role=AccessRole.ADMIN,
        channel="diretoria",
    )
