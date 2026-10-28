"""
core/estimativa_tempo.py - Heurística e calibração de tempo de tarefas com base em histórico real.
Salva registros em logs/tempos_tarefas.json.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


class EstimadorTempo:
    """Calcula e calibra estimativas de duração de tarefas."""

    def __init__(self, caminho_historico: Optional[Path] = None):
        self.caminho = caminho_historico or (LOGS_DIR / "tempos_tarefas.json")
        self.caminho.parent.mkdir(parents=True, exist_ok=True)

    def _carregar_historico(self) -> List[Dict[str, Any]]:
        if not self.caminho.exists():
            return []
        try:
            with open(self.caminho, "r", encoding="utf-8") as f:
                dados = json.load(f)
                return dados if isinstance(dados, list) else []
        except Exception:
            return []

    def _salvar_historico(self, dados: List[Dict[str, Any]]) -> None:
        fd = os.open(self.caminho, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)

    def estimar_segundos(self, tipo_tarefa: str, num_etapas: int = 1, requer_llm: bool = True) -> float:
        """Calcula estimativa com base em histórico real e complexidade."""
        historico = self._carregar_historico()
        tempos_reais = [
            item["tempo_real_s"]
            for item in historico
            if item.get("tipo") == tipo_tarefa and "tempo_real_s" in item
        ]

        if tempos_reais:
            media_real = sum(tempos_reais) / len(tempos_reais)
            return max(5.0, media_real)

        # Heurística inicial
        base = 8.0 * max(1, num_etapas)
        if requer_llm:
            base += 6.0
        return max(5.0, base)

    def formatar_estimativa(self, segundos: float) -> str:
        """Retorna texto elegante de aproximação ('cerca de X minutos', 'entre X e Y segundos')."""
        seg = int(round(segundos))
        if seg < 60:
            min_s = max(5, seg - 5)
            max_s = seg + 10
            return f"entre {min_s} e {max_s} segundos"
        minutos = round(seg / 60.0, 1)
        if minutos == int(minutos):
            return f"cerca de {int(minutos)} minuto{'s' if minutos > 1 else ''}"
        return f"cerca de {minutos} minutos"

    def registrar_execucao(
        self, tipo_tarefa: str, tempo_estimado_s: float, tempo_real_s: float, descricao: str = ""
    ) -> None:
        """Salva a comparação de tempo para calibrar futuras tarefas."""
        historico = self._carregar_historico()
        historico.append({
            "timestamp": datetime.now().isoformat(),
            "tipo": tipo_tarefa,
            "descricao": descricao,
            "tempo_estimado_s": round(tempo_estimado_s, 2),
            "tempo_real_s": round(tempo_real_s, 2),
        })
        self._salvar_historico(historico)
