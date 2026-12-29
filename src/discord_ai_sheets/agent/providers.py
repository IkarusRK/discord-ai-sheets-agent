from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

import httpx
from pydantic import BaseModel, Field

from discord_ai_sheets.config import Settings
from discord_ai_sheets.models import ToolCall


class LLMMessage(BaseModel):
    """Resposta normalizada retornada por qualquer provedor de LLM."""

    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)


class LLMProvider(ABC):
    """Interface plugavel para provedores de LLM com suporte a Function/Tool Calling."""

    name: str = "base"

    @abstractmethod
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMMessage:
        """Executa uma rodada de chat completion com definicoes de ferramentas."""


class OllamaProvider(LLMProvider):
    """Provedor local via Ollama (/api/chat) com suporte nativo a Tool Calling."""

    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 45.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMMessage:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(f"{self.base_url}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()

        msg = data.get("message", {})
        parsed_calls: list[ToolCall] = []
        for idx, raw_call in enumerate(msg.get("tool_calls") or [], start=1):
            fn = raw_call.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
            parsed_calls.append(
                ToolCall(
                    id=raw_call.get("id") or f"ollama_call_{idx}",
                    name=fn.get("name", ""),
                    arguments=args,
                )
            )
        return LLMMessage(content=msg.get("content") or "", tool_calls=parsed_calls)


class OpenAICompatibleProvider(LLMProvider):
    """Provedor compativel com API OpenAI (OpenAI, Gemini OpenAI-compat, Groq, OpenRouter)."""

    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 45.0) -> None:
        if not api_key:
            raise ValueError("LLM_API_KEY e obrigatoria para LLM_PROVIDER=openai_compatible.")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMMessage:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.1,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        choice = (data.get("choices") or [{}])[0].get("message", {})
        parsed_calls: list[ToolCall] = []
        for idx, raw_call in enumerate(choice.get("tool_calls") or [], start=1):
            fn = raw_call.get("function", {})
            raw_args = fn.get("arguments") or "{}"
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            parsed_calls.append(
                ToolCall(
                    id=raw_call.get("id") or f"oai_call_{idx}",
                    name=fn.get("name", ""),
                    arguments=args,
                )
            )
        return LLMMessage(content=choice.get("content") or "", tool_calls=parsed_calls)


class HeuristicDemoProvider(LLMProvider):
    """Provedor deterministico offline para demonstracoes e testes sem custo de API.

    Mapeia intencoes comuns em portugues para chamadas reais de Tool Calling e
    formata a resposta executiva a partir dos dados devolvidos pelas ferramentas.
    """

    name = "demo"

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMMessage:
        tool_messages = [m for m in messages if m.get("role") == "tool"]
        if tool_messages:
            return LLMMessage(content=self._format_tool_results(tool_messages))

        user_prompt = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                user_prompt = str(msg.get("content") or "")
                break

        tool_call = self._plan_tool_call(user_prompt)
        if tool_call is not None:
            return LLMMessage(content="", tool_calls=[tool_call])

        return LLMMessage(
            content=(
                "Posso consultar abas, calcular metricas, exportar CSVs ou registrar lancamentos.\n"
                "Exemplos: 'listar abas', 'total de vendas por regiao', 'vendas pendentes', "
                "'despesas por categoria', 'estoque', 'exportar relatorio de vendas'."
            )
        )

    @staticmethod
    def _plan_tool_call(prompt: str) -> ToolCall | None:
        text = prompt.lower().strip()

        # operacoes de escrita (exige role admin via RBAC)
        if any(k in text for k in ("adicionar", "registrar", "inserir", "lancar", "nova venda", "nova despesa")):
            pairs = dict(re.findall(r"(\w+)\s*=\s*([^,;]+)", prompt))
            if "despesa" in text:
                row = {
                    "Categoria": pairs.get("Categoria", "Operacional").strip(),
                    "Fornecedor": pairs.get("Fornecedor", "Fornecedor Demo").strip(),
                    "Centro_Custo": pairs.get("Centro_Custo", "Operacoes").strip(),
                    "Valor": float(pairs.get("Valor", 450.0)),
                    "Status": pairs.get("Status", "Aberto").strip(),
                }
                return ToolCall(
                    id="demo_append_despesa",
                    name="append_row",
                    arguments={"sheet_name": "Despesas", "row_data": row},
                )
            row = {
                "Cliente": pairs.get("Cliente", "Cliente Demo Ltda").strip(),
                "Regiao": pairs.get("Regiao", "Nordeste").strip(),
                "Produto": pairs.get("Produto", "Licenca ERP Cloud").strip(),
                "Quantidade": int(pairs.get("Quantidade", 2)),
                "Valor_Unitario": float(pairs.get("Valor_Unitario", 890.0)),
                "Status": pairs.get("Status", "Pago").strip(),
            }
            return ToolCall(
                id="demo_append_venda",
                name="append_row",
                arguments={"sheet_name": "Vendas", "row_data": row},
            )

        if any(k in text for k in ("exportar", "csv", "baixar relatorio", "gerar relatorio")):
            sheet = "Vendas"
            if "despesa" in text:
                sheet = "Despesas"
            elif "estoque" in text:
                sheet = "Estoque"
            filters: list[dict[str, Any]] = []
            if "nordeste" in text:
                filters.append({"column": "Regiao", "operator": "eq", "value": "Nordeste"})
            elif "pendente" in text:
                filters.append({"column": "Status", "operator": "eq", "value": "Pendente"})
            return ToolCall(
                id="demo_export",
                name="export_report",
                arguments={"sheet_name": sheet, "filters": filters, "filename_prefix": "relatorio"},
            )

        if any(k in text for k in ("abas", "planilhas", "estrutura", "colunas", "quais dados")):
            return ToolCall(id="demo_list", name="list_sheets", arguments={})

        if any(k in text for k in ("total", "soma", "faturamento", "media", "ticket", "quanto", "resumo")):
            operation = "avg" if ("media" in text or "ticket" in text) else "sum"
            if "despesa" in text or "gasto" in text or "custo" in text:
                group_by = "Categoria" if "categoria" in text else ("Centro_Custo" if "centro" in text else None)
                return ToolCall(
                    id="demo_agg_despesas",
                    name="aggregate_metrics",
                    arguments={
                        "sheet_name": "Despesas",
                        "metric_column": "Valor",
                        "operation": operation,
                        "group_by": group_by,
                    },
                )
            group_by = None
            if "regiao" in text or "região" in text:
                group_by = "Regiao"
            elif "produto" in text:
                group_by = "Produto"
            elif "status" in text:
                group_by = "Status"
            filters = []
            if "nordeste" in text:
                filters.append({"column": "Regiao", "operator": "eq", "value": "Nordeste"})
            elif "pago" in text or "pagas" in text:
                filters.append({"column": "Status", "operator": "eq", "value": "Pago"})
            return ToolCall(
                id="demo_agg_vendas",
                name="aggregate_metrics",
                arguments={
                    "sheet_name": "Vendas",
                    "metric_column": "Valor_Total",
                    "operation": operation,
                    "group_by": group_by,
                    "filters": filters,
                },
            )

        if "estoque" in text or "sku" in text or "hardware" in text:
            filters = [{"column": "Quantidade", "operator": "lte", "value": 6}] if "baixo" in text or "critico" in text else []
            return ToolCall(
                id="demo_query_estoque",
                name="query_sheet",
                arguments={"sheet_name": "Estoque", "filters": filters, "limit": 20},
            )

        if "despesa" in text or "fornecedor" in text:
            filters = [{"column": "Status", "operator": "eq", "value": "Aberto"}] if "aberto" in text else []
            return ToolCall(
                id="demo_query_despesas",
                name="query_sheet",
                arguments={"sheet_name": "Despesas", "filters": filters, "limit": 20},
            )

        if "venda" in text or "cliente" in text or "pendente" in text or "nordeste" in text:
            filters = []
            if "pendente" in text:
                filters.append({"column": "Status", "operator": "eq", "value": "Pendente"})
            if "nordeste" in text:
                filters.append({"column": "Regiao", "operator": "eq", "value": "Nordeste"})
            if "sudeste" in text:
                filters.append({"column": "Regiao", "operator": "eq", "value": "Sudeste"})
            return ToolCall(
                id="demo_query_vendas",
                name="query_sheet",
                arguments={"sheet_name": "Vendas", "filters": filters, "limit": 20},
            )

        return None

    @staticmethod
    def _format_tool_results(tool_messages: list[dict[str, Any]]) -> str:
        sections: list[str] = []
        for msg in tool_messages:
            payload = json.loads(msg["content"])
            tool_name = payload.get("tool_name", "tool")
            if not payload.get("success"):
                sections.append(f"Nao foi possivel executar `{tool_name}`: {payload.get('error')}")
                continue

            data = payload.get("data", {})
            if tool_name == "list_sheets":
                lines = ["**Abas disponiveis na planilha:**"]
                for item in data.get("sheets", []):
                    ro = " (somente leitura)" if item.get("read_only") else ""
                    lines.append(
                        f"- **{item['sheet_name']}**{ro}: {item['row_count']} linhas | "
                        f"Colunas: {', '.join(item['columns'])}"
                    )
                sections.append("\n".join(lines))

            elif tool_name == "aggregate_metrics":
                sheet = data["sheet_name"]
                col = data["metric_column"]
                op = data["operation"].upper()
                if "breakdown" in data:
                    lines = [f"**{op} de `{col}` em `{sheet}` por `{data['group_by']}`** ({data['matched_rows']} linhas):"]
                    for grp, val in data["breakdown"].items():
                        lines.append(f"- **{grp}**: R$ {val:,.2f}")
                    sections.append("\n".join(lines))
                else:
                    val = data["result"]
                    formatted = f"{val}" if op == "COUNT" else f"R$ {val:,.2f}"
                    sections.append(
                        f"**{op} de `{col}` em `{sheet}`** ({data['matched_rows']} linhas): **{formatted}**"
                    )

            elif tool_name == "query_sheet":
                rows = data.get("rows", [])
                lines = [
                    f"**Consulta em `{data['sheet_name']}`** ({data['total_matched']} registros encontrados):"
                ]
                for row in rows[:8]:
                    preview = " | ".join(f"{k}: {v}" for k, v in list(row.items())[:5])
                    lines.append(f"- {preview}")
                if data["total_matched"] > 8:
                    lines.append(f"_...e mais {data['total_matched'] - 8} registros._")
                sections.append("\n".join(lines))

            elif tool_name == "export_report":
                sections.append(
                    f"Relatorio CSV da aba **`{data['sheet_name']}`** gerado com sucesso: `{data['filename']}`."
                )

            elif tool_name == "append_row":
                sections.append(
                    f"Registro inserido com sucesso na aba **`{data['sheet_name']}`** "
                    f"(linha {data.get('row_number', '?')}): `{data.get('inserted_row')}`."
                )

        return "\n\n".join(sections)


def build_provider(settings: Settings) -> LLMProvider:
    """Instancia o provedor de LLM configurado via variaveis de ambiente."""
    if settings.llm_provider == "ollama":
        return OllamaProvider(
            base_url=settings.llm_base_url,
            model=settings.llm_model,
            timeout=settings.llm_timeout_seconds,
        )
    if settings.llm_provider == "openai_compatible":
        return OpenAICompatibleProvider(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout=settings.llm_timeout_seconds,
        )
    return HeuristicDemoProvider()
