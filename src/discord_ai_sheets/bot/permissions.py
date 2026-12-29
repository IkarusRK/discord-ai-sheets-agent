from __future__ import annotations

from discord_ai_sheets.models import AccessRole

ROLE_PRIORITY: dict[AccessRole, int] = {
    AccessRole.VIEWER: 1,
    AccessRole.ANALYST: 2,
    AccessRole.ADMIN: 3,
}

TOOL_REQUIRED_ROLE: dict[str, AccessRole] = {
    "list_sheets": AccessRole.VIEWER,
    "query_sheet": AccessRole.VIEWER,
    "aggregate_metrics": AccessRole.VIEWER,
    "export_report": AccessRole.ANALYST,
    "append_row": AccessRole.ADMIN,
}


class RBACPolicy:
    """Resolve cargos do Discord para niveis de acesso e valida permissao por ferramenta."""

    def __init__(self, admin_roles: set[str], analyst_roles: set[str]) -> None:
        self.admin_roles = {r.strip().lower() for r in admin_roles if r.strip()}
        self.analyst_roles = {r.strip().lower() for r in analyst_roles if r.strip()}

    def resolve_role(self, discord_role_names: list[str], is_guild_admin: bool = False) -> AccessRole:
        if is_guild_admin:
            return AccessRole.ADMIN
        normalized = {name.strip().lower() for name in discord_role_names}
        if normalized & self.admin_roles:
            return AccessRole.ADMIN
        if normalized & self.analyst_roles:
            return AccessRole.ANALYST
        return AccessRole.VIEWER

    def can_execute(self, user_role: AccessRole, tool_name: str) -> tuple[bool, str]:
        required = TOOL_REQUIRED_ROLE.get(tool_name, AccessRole.ADMIN)
        if ROLE_PRIORITY[user_role] >= ROLE_PRIORITY[required]:
            return True, ""
        return (
            False,
            f"Permissao negada: a ferramenta '{tool_name}' exige papel '{required.value}', "
            f"mas o usuario possui papel '{user_role.value}'.",
        )
