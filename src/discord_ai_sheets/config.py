from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuracao centralizada via variaveis de ambiente (.env)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Discord
    discord_bot_token: str = Field(default="", description="Token do bot no Discord")
    discord_guild_id: str = Field(default="", description="ID opcional do servidor para sync rapido")

    # RBAC
    rbac_admin_roles: str = Field(default="Admin,Diretoria,Financeiro-Admin")
    rbac_analyst_roles: str = Field(default="Analista,Comercial,Operacoes")

    # LLM Provider
    llm_provider: Literal["demo", "ollama", "openai_compatible"] = Field(default="demo")
    llm_model: str = Field(default="llama3.1:8b")
    llm_base_url: str = Field(default="http://localhost:11434")
    llm_api_key: str = Field(default="")
    llm_timeout_seconds: float = Field(default=45.0, ge=1.0, le=300.0)

    # Storage
    storage_backend: Literal["excel", "google_sheets"] = Field(default="excel")
    excel_workbook_path: Path = Field(default=Path("data/empresa_demo.xlsx"))
    export_dir: Path = Field(default=Path("data/exports"))
    google_sheets_spreadsheet_id: str = Field(default="")
    google_service_account_file: Path = Field(default=Path("credentials/google-service-account.json"))

    # Audit & Logging
    audit_log_path: Path = Field(default=Path("logs/audit.jsonl"))
    log_level: str = Field(default="INFO")

    @property
    def admin_role_set(self) -> set[str]:
        return {r.strip().lower() for r in self.rbac_admin_roles.split(",") if r.strip()}

    @property
    def analyst_role_set(self) -> set[str]:
        return {r.strip().lower() for r in self.rbac_analyst_roles.split(",") if r.strip()}
