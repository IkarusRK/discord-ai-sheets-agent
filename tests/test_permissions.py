from __future__ import annotations

from discord_ai_sheets.bot.permissions import RBACPolicy
from discord_ai_sheets.models import AccessRole


def test_role_resolution_hierarchy(rbac_policy: RBACPolicy) -> None:
    assert rbac_policy.resolve_role(["Membro"]) == AccessRole.VIEWER
    assert rbac_policy.resolve_role(["Membro", "Comercial"]) == AccessRole.ANALYST
    assert rbac_policy.resolve_role(["Comercial", "Diretoria"]) == AccessRole.ADMIN
    assert rbac_policy.resolve_role([], is_guild_admin=True) == AccessRole.ADMIN


def test_rbac_tool_permissions(rbac_policy: RBACPolicy) -> None:
    # Viewer pode ler, mas nao exportar nem escrever
    assert rbac_policy.can_execute(AccessRole.VIEWER, "query_sheet")[0] is True
    assert rbac_policy.can_execute(AccessRole.VIEWER, "export_report")[0] is False
    assert rbac_policy.can_execute(AccessRole.VIEWER, "append_row")[0] is False

    # Analyst pode exportar, mas nao escrever
    assert rbac_policy.can_execute(AccessRole.ANALYST, "export_report")[0] is True
    assert rbac_policy.can_execute(AccessRole.ANALYST, "append_row")[0] is False

    # Admin pode tudo
    assert rbac_policy.can_execute(AccessRole.ADMIN, "append_row")[0] is True
