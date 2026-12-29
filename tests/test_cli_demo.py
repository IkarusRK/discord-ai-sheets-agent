from __future__ import annotations

from pathlib import Path

from discord_ai_sheets.cli_demo import main


def test_cli_demo_one_shot_prompt(monkeypatch, tmp_path: Path, capsys) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    monkeypatch.setenv("EXCEL_WORKBOOK_PATH", str(tmp_path / "cli_demo.xlsx"))
    monkeypatch.setenv("EXPORT_DIR", str(tmp_path / "exports"))
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))

    exit_code = main(["--prompt", "total de vendas por regiao", "--role", "analyst"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Nordeste" in captured.out
    assert "26,620.00" in captured.out
