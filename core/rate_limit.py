"""
core/rate_limit.py - Controle de limites de requisição (RPM, RPD),
leitura de cabeçalhos HTTP e persistência do contador diário de tokens.
"""
from __future__ import annotations

import json
import os
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


class RateLimitTracker:
    """Gerencia limites de taxa e contagem diária de tokens e requisições."""

    def __init__(self, caminho_arquivo: Optional[Path] = None):
        self.caminho = caminho_arquivo or (LOGS_DIR / "uso_modelos.json")
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        # Bloqueios temporários por modelo (ex: após 429 ou esgotamento): timestamp de expiração
        self.bloqueados_ate: Dict[str, float] = {}
        # Janela deslizante de requisições por minuto: provedor -> deque de timestamps
        self.janela_rpm: Dict[str, deque] = {}

    def _chave(self, provedor: str, modelo: str) -> str:
        return f"{provedor}:{modelo}"

    def _data_hoje_local(self) -> str:
        """Usa a data local do sistema para que 'hoje' coincida com a tela do usuário."""
        return datetime.now().astimezone().strftime("%Y-%m-%d")

    def _carregar_dados(self) -> Dict[str, Any]:
        if not self.caminho.exists():
            return {}
        try:
            with open(self.caminho, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _salvar_dados(self, dados: Dict[str, Any]) -> None:
        fd = os.open(self.caminho, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)

    def esta_bloqueado(self, provedor: str, modelo: str) -> Tuple[bool, float]:
        """Verifica se o modelo está bloqueado por rate limit ou erro 429 recente."""
        chave = self._chave(provedor, modelo)
        agora = time.time()
        ate = self.bloqueados_ate.get(chave, 0.0)
        if ate > agora:
            return True, ate - agora

        # Checar janela de 60s
        timestamps = self.janela_rpm.setdefault(provedor, deque())
        while timestamps and timestamps[0] <= agora - 60.0:
            timestamps.popleft()

        return False, 0.0

    def bloquear_temporariamente(self, provedor: str, modelo: str, segundos: float) -> None:
        """Marca o modelo como bloqueado por N segundos."""
        chave = self._chave(provedor, modelo)
        self.bloqueados_ate[chave] = time.time() + max(segundos, 5.0)

    def registrar_requisicao_feita(self, provedor: str) -> None:
        agora = time.time()
        timestamps = self.janela_rpm.setdefault(provedor, deque())
        timestamps.append(agora)

    def processar_cabecalhos(
        self,
        provedor: str,
        modelo: str,
        headers: Dict[str, str],
        status_code: int = 200,
    ) -> None:
        """Lê os cabeçalhos de rate limit retornados pela API."""
        headers_low = {k.lower(): v for k, v in headers.items()}
        chave = self._chave(provedor, modelo)

        # 1. Trata erro 429 ou Retry-After
        retry_after = headers_low.get("retry-after")
        if status_code == 429 or retry_after:
            try:
                segundos = float(retry_after) if retry_after else 60.0
            except ValueError:
                segundos = 60.0
            self.bloquear_temporariamente(provedor, modelo, segundos)
            return

        # 2. Cabeçalhos de reset específicos (OpenAI, Groq, Gemini)
        # Ex: x-ratelimit-reset-requests, x-ratelimit-remaining-requests
        rem_req = headers_low.get("x-ratelimit-remaining-requests")
        if rem_req is not None:
            try:
                if int(rem_req) <= 0:
                    reset_req = headers_low.get("x-ratelimit-reset-requests", "60")
                    # Pode ser formato '6s', '1m', ou float
                    tempo_s = self._parse_tempo(reset_req)
                    self.bloquear_temporariamente(provedor, modelo, tempo_s)
            except ValueError:
                pass

        rem_tokens = headers_low.get("x-ratelimit-remaining-tokens")
        if rem_tokens is not None:
            try:
                if int(rem_tokens) <= 50:
                    reset_tokens = headers_low.get("x-ratelimit-reset-tokens", "60")
                    tempo_s = self._parse_tempo(reset_tokens)
                    self.bloquear_temporariamente(provedor, modelo, tempo_s)
            except ValueError:
                pass

    def _parse_tempo(self, val: str) -> float:
        val = str(val).strip().lower()
        if val.endswith("ms"):
            return float(val[:-2]) / 1000.0
        if val.endswith("s"):
            return float(val[:-1])
        if val.endswith("m"):
            return float(val[:-1]) * 60.0
        if val.endswith("h"):
            return float(val[:-1]) * 3600.0
        try:
            return float(val)
        except ValueError:
            return 60.0

    def registrar_consumo(
        self,
        provedor: str,
        modelo: str,
        tokens_prompt: int,
        tokens_resposta: int,
        custo_usd: Optional[float] = None,
    ) -> None:
        """Acumula o consumo de tokens e requisições no arquivo persistente."""
        dados = self._carregar_dados()
        hoje = self._data_hoje_local()
        dia_dados = dados.setdefault(hoje, {})
        chave = self._chave(provedor, modelo)
        mod_dados = dia_dados.setdefault(
            chave,
            {"requisicoes": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        )

        mod_dados["requisicoes"] += 1
        mod_dados["prompt_tokens"] += tokens_prompt
        mod_dados["completion_tokens"] += tokens_resposta
        mod_dados["total_tokens"] += (tokens_prompt + tokens_resposta)
        if custo_usd is not None:
            try:
                custo = float(custo_usd)
                if custo >= 0:
                    mod_dados["custo_usd"] = round(float(mod_dados.get("custo_usd", 0.0)) + custo, 8)
                    mod_dados["requisicoes_com_custo"] = int(mod_dados.get("requisicoes_com_custo", 0)) + 1
            except (TypeError, ValueError):
                pass

        self._salvar_dados(dados)

    def obter_resumo_uso_hoje(self) -> str:
        """Gera string elegante informando o total de uso hoje."""
        dados = self._carregar_dados()
        hoje = self._data_hoje_local()
        dia_dados = dados.get(hoje, {})

        if not dia_dados:
            return "Senhor, ainda não houve consumo de tokens ou requisições hoje."

        linhas = [f"Resumo de consumo de hoje ({hoje}):"]
        total_geral_tokens = 0
        total_geral_req = 0

        for chave, info in dia_dados.items():
            req = info.get("requisicoes", 0)
            tok = info.get("total_tokens", 0)
            total_geral_req += req
            total_geral_tokens += tok
            linhas.append(f"• {chave}: {req} requisições, {tok} tokens.")

        linhas.append(f"Total: {total_geral_req} requisições e {total_geral_tokens} tokens.")
        return "\n".join(linhas)

    def obter_uso_hoje(self) -> Dict[str, Any]:
        """Retorna os totais reais do dia para a telemetria da interface."""
        dados = self._carregar_dados().get(self._data_hoje_local(), {})
        resultado: Dict[str, Any] = {
            "requisicoes": sum(int(info.get("requisicoes", 0)) for info in dados.values()),
            "tokens": sum(int(info.get("total_tokens", 0)) for info in dados.values()),
        }
        custos = [float(info["custo_usd"]) for info in dados.values() if "custo_usd" in info]
        if custos:
            resultado["custo_usd_informado"] = round(sum(custos), 8)
            resultado["requisicoes_com_custo"] = sum(int(info.get("requisicoes_com_custo", 0)) for info in dados.values())
        return resultado
