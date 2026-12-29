from __future__ import annotations

import json
from typing import Any

from discord_ai_sheets.agent.providers import LLMProvider
from discord_ai_sheets.agent.tools import TOOL_DEFINITIONS, ToolExecutor
from discord_ai_sheets.models import AgentResponse, ToolExecutionResult, UserContext

SYSTEM_PROMPT = (
    "Voce e um agente corporativo especialista em analise e operacao de planilhas empresariais "
    "integrado ao Discord. Sempre use as ferramentas estruturadas disponiveis para consultar, "
    "agregar, exportar ou inserir dados; nunca invente numeros ou registros. "
    "Respeite restricoes de permissao (RBAC): se uma ferramenta retornar erro de permissao, "
    "explique claramente ao usuario qual papel e necessario. Responda em portugues de forma objetiva."
)


class SheetsAgentOrchestrator:
    """Orquestra o loop multi-turno entre LLM, ferramentas validadas, RBAC e auditoria."""

    def __init__(
        self,
        provider: LLMProvider,
        tool_executor: ToolExecutor,
        max_steps: int = 4,
    ) -> None:
        self.provider = provider
        self.tool_executor = tool_executor
        self.max_steps = max_steps

    async def handle_prompt(self, prompt: str, user: UserContext) -> AgentResponse:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": prompt.strip(),
            },
        ]
        executed_results: list[ToolExecutionResult] = []
        exported_files: list[str] = []

        for _ in range(self.max_steps):
            llm_msg = await self.provider.complete(messages=messages, tools=TOOL_DEFINITIONS)

            if not llm_msg.tool_calls:
                return AgentResponse(
                    answer=llm_msg.content.strip() or "Operacao concluida.",
                    tool_calls_executed=executed_results,
                    exported_files=exported_files,
                    provider=self.provider.name,
                )

            messages.append(
                {
                    "role": "assistant",
                    "content": llm_msg.content,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                            },
                        }
                        for tc in llm_msg.tool_calls
                    ],
                }
            )

            for tc in llm_msg.tool_calls:
                result = self.tool_executor.execute(tc, user=user)
                executed_results.append(result)
                if (
                    result.success
                    and tc.name == "export_report"
                    and isinstance(result.data, dict)
                    and result.data.get("exported_file")
                ):
                    exported_files.append(str(result.data["exported_file"]))

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": result.model_dump_json(),
                    }
                )

        return AgentResponse(
            answer="Limite maximo de passos de ferramentas atingido sem resposta final do modelo.",
            tool_calls_executed=executed_results,
            exported_files=exported_files,
            provider=self.provider.name,
        )
