"""
core/auditoria.py - Registro seguro de auditoria de eventos e ações sensíveis.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


class Auditoria:
    """Gerencia logs de auditoria em logs/auditoria.log."""

    def __init__(self, log_path: Optional[Path] = None):
        self.log_path = log_path or (LOGS_DIR / "auditoria.log")
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def registrar(
        self,
        evento: str,
        detalhes: Dict[str, Any],
        usuario: Optional[str] = None,
        sucesso: bool = True,
    ) -> None:
        """Registra uma linha estruturada em formato JSONL."""
        registro = {
            "timestamp": datetime.now().isoformat(),
            "evento": evento,
            "usuario": usuario or "desconhecido",
            "sucesso": sucesso,
            "detalhes": detalhes,
        }
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")


# Instância global compartilhada
auditoria = Auditoria()
