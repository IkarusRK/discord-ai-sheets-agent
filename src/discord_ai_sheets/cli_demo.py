from __future__ import annotations

import argparse
import asyncio
import sys

from discord_ai_sheets.bot.discord_bot import build_runtime
from discord_ai_sheets.config import Settings
from discord_ai_sheets.models import AccessRole, UserContext


async def _run_once(prompt: str, role: AccessRole, settings: Settings) -> int:
    orchestrator, _, _, _ = build_runtime(settings)
    user = UserContext(
        user_id="cli-demo-user",
        username="RecruiterDemo",
        discord_roles=[role.value],
        access_role=role,
        channel="cli",
    )
    response = await orchestrator.handle_prompt(prompt, user)
    print(response.answer)
    if response.exported_files:
        print(f"\nArquivos exportados: {', '.join(response.exported_files)}")
    return 0


async def _run_interactive(role: AccessRole, settings: Settings) -> int:
    orchestrator, _, _, _ = build_runtime(settings)
    user = UserContext(
        user_id="cli-demo-user",
        username="OperadorLocal",
        discord_roles=[role.value],
        access_role=role,
        channel="cli",
    )
    print("=" * 64)
    print(f"Discord AI Sheets Agent — Modo CLI ({settings.llm_provider} | RBAC: {role.value})")
    print("Digite sua pergunta sobre a planilha demo ou 'sair' para encerrar.")
    print("=" * 64)

    while True:
        try:
            prompt = input("\nVoce> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nEncerrando.")
            return 0
        if not prompt:
            continue
        if prompt.lower() in {"sair", "exit", "quit"}:
            return 0
        response = await orchestrator.handle_prompt(prompt, user)
        print(f"\nAgente>\n{response.answer}")
        if response.exported_files:
            print(f"[CSV gerado: {', '.join(response.exported_files)}]")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="CLI de demonstracao local do Discord AI Sheets Agent (sem necessidade de token Discord)."
    )
    parser.add_argument("--prompt", "-p", type=str, default="", help="Executa uma pergunta unica e encerra.")
    parser.add_argument(
        "--role",
        "-r",
        choices=[r.value for r in AccessRole],
        default=AccessRole.ANALYST.value,
        help="Simula o papel RBAC do usuario (viewer, analyst, admin).",
    )
    args = parser.parse_args(argv)
    settings = Settings()
    role = AccessRole(args.role)

    if args.prompt:
        return asyncio.run(_run_once(args.prompt, role, settings))
    return asyncio.run(_run_interactive(role, settings))


if __name__ == "__main__":
    sys.exit(main())
