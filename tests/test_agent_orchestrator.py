from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from discord_ai_sheets.agent.orchestrator import SheetsAgentOrchestrator
from discord_ai_sheets.agent.providers import HeuristicDemoProvider, LLMMessage, LLMProvider
from discord_ai_sheets.agent.tools import ToolExecutor
from discord_ai_sheets.audit import AuditLogger
from discord_ai_sheets.bot.permissions import RBACPolicy
from discord_ai_sheets.models import ToolCall, UserContext
from discord_ai_sheets.storage.excel_store import ExcelSheetStore


class ScriptedLLMProvider(LLMProvider):
    """LLM deterministico em memoria para testar o loop multi-step de Tool Calling."""

    name = "scripted-test"

    def __init__(self, turns: list[LLMMessage]) -> None:
        self._turns = list(turns)
        self.received_messages: list[list[dict[str, Any]]] = []

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMMessage:
        self.received_messages.append(list(messages))
        return self._turns.pop(0)


@pytest.mark.asyncio
async def test_orchestrator_runs_tool_and_returns_answer(
    temp_store: ExcelSheetStore,
    rbac_policy: RBACPolicy,
    audit_logger: AuditLogger,
    analyst_user: UserContext,
    tmp_path: Path,
) -> None:
    provider = ScriptedLLMProvider(
        turns=[
            LLMMessage(
                content="",
                tool_calls=[
                    ToolCall(
                        id="c1",
                        name="aggregate_metrics",
                        arguments={
                            "sheet_name": "Vendas",
                            "metric_column": "Valor_Total",
                            "operation": "sum",
                        },
                    )
                ],
            ),
            LLMMessage(content="O faturamento total registrado e de R$ 60.260,00."),
        ]
    )
    executor = ToolExecutor(temp_store, rbac_policy, audit_logger, export_dir=tmp_path / "exports")
    orchestrator = SheetsAgentOrchestrator(provider=provider, tool_executor=executor)

    response = await orchestrator.handle_prompt("Qual o faturamento total?", analyst_user)

    assert "60.260,00" in response.answer
    assert len(response.tool_calls_executed) == 1
    assert response.tool_calls_executed[0].success is True
    assert response.tool_calls_executed[0].data["result"] == 60260.0

    # Verifica se o resultado da tool foi repassado ao LLM na segunda rodada
    second_turn_msgs = provider.received_messages[1]
    tool_msg = next(m for m in second_turn_msgs if m["role"] == "tool")
    parsed = json.loads(tool_msg["content"])
    assert parsed["data"]["result"] == 60260.0


@pytest.mark.asyncio
async def test_rbac_blocks_write_tool_for_viewer_and_audits_denial(
    temp_store: ExcelSheetStore,
    rbac_policy: RBACPolicy,
    audit_logger: AuditLogger,
    viewer_user: UserContext,
    tmp_path: Path,
) -> None:
    executor = ToolExecutor(temp_store, rbac_policy, audit_logger, export_dir=tmp_path / "exports")
    orchestrator = SheetsAgentOrchestrator(provider=HeuristicDemoProvider(), tool_executor=executor)

    response = await orchestrator.handle_prompt(
        "adicionar venda Cliente=Teste SA, Regiao=Nordeste, Quantidade=2, Valor_Unitario=500",
        viewer_user,
    )

    assert len(response.tool_calls_executed) == 1
    assert response.tool_calls_executed[0].success is False
    assert response.tool_calls_executed[0].denied_by_rbac is True
    assert "Permissao negada" in response.answer

    entries = audit_logger.recent_entries(limit=1)
    assert entries[0].status == "denied"
    assert entries[0].tool_name == "append_row"


@pytest.mark.asyncio
async def test_admin_can_append_row_and_analyst_can_export_csv(
    temp_store: ExcelSheetStore,
    rbac_policy: RBACPolicy,
    audit_logger: AuditLogger,
    admin_user: UserContext,
    analyst_user: UserContext,
    tmp_path: Path,
) -> None:
    executor = ToolExecutor(temp_store, rbac_policy, audit_logger, export_dir=tmp_path / "exports")
    orchestrator = SheetsAgentOrchestrator(provider=HeuristicDemoProvider(), tool_executor=executor)

    add_resp = await orchestrator.handle_prompt(
        "registrar venda Cliente=Bahia Cloud, Regiao=Nordeste, Produto=Suite BI, Quantidade=2, Valor_Unitario=1500",
        admin_user,
    )
    assert add_resp.tool_calls_executed[0].success is True
    assert "Bahia Cloud" in add_resp.answer

    exp_resp = await orchestrator.handle_prompt("exportar relatorio csv de vendas nordeste", analyst_user)
    assert exp_resp.tool_calls_executed[0].success is True
    assert len(exp_resp.exported_files) == 1
    assert Path(exp_resp.exported_files[0]).exists()


@pytest.mark.asyncio
async def test_append_to_auditoria_is_blocked_by_pydantic(
    temp_store: ExcelSheetStore,
    rbac_policy: RBACPolicy,
    audit_logger: AuditLogger,
    admin_user: UserContext,
    tmp_path: Path,
) -> None:
    executor = ToolExecutor(temp_store, rbac_policy, audit_logger, export_dir=tmp_path / "exports")
    result = executor.execute(
        ToolCall(
            id="bad_audit_write",
            name="append_row",
            arguments={"sheet_name": "Auditoria", "row_data": {"Username": "hacker"}},
        ),
        user=admin_user,
    )
    assert result.success is False
    assert "somente-leitura" in (result.error or "")
