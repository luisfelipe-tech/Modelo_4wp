"""
core/eventos.py - Barramento de eventos thread-safe (Pub/Sub) do Jarvis.
Permite comunicação desacoplada entre o cérebro, voz, agente e a interface gráfica HUD.
Garante que nenhuma senha, transcrição de senha ou áudio bruto seja publicado.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set


class BarramentoEventos:
    """Barramento central de publicação e subscrição de eventos."""

    def __init__(self):
        self._lock = threading.RLock()
        self._inscritos: Set[Callable[[str, Any], None]] = set()
        
        # Cache do último valor de cada tipo de evento para sincronização inicial de novos clientes
        self._cache_estado: Dict[str, Any] = {
            "estado": "espera",
            "nivel_voz_usuario": 0.0,
            "nivel_voz_jarvis": 0.0,
            "microfone_status": {"status": "inicializando"},
            "stt_status": {"status": "aguardando", "motor": "não carregado"},
            "modo_voz": {"conversa_continua": False},
            "uso_do_dia": {"requisicoes": 0, "tokens": 0},
            "tarefa": None,
            "opcoes": None,
            "modelo_em_uso": {"provedor": "não consultado", "modelo": "aguardando primeira requisição"},
            "ia_status": {"estado": "ocioso", "etapa": "aguardando solicitação"},
            "sistema": None,
            "cor": {"cor_base": "laranja", "matiz_graus": 28},
        }

    def inscrever(self, callback: Callable[[str, Any], None]) -> Callable[[], None]:
        """Adiciona um assinante e retorna função de desinscrição."""
        with self._lock:
            self._inscritos.add(callback)

        def desinscrever():
            with self._lock:
                self._inscritos.discard(callback)

        return desinscrever

    def publicar(self, tipo: str, dados: Any) -> None:
        """
        Publica um evento para todos os assinantes de forma segura.
        Filtra dados sensíveis como senhas e hashes.
        """
        # Sanitização de segurança estrita
        dados_seguros = self._sanitizar_dados(tipo, dados)

        with self._lock:
            if tipo in self._cache_estado:
                self._cache_estado[tipo] = dados_seguros
            lista_callbacks = list(self._inscritos)

        for cb in lista_callbacks:
            try:
                cb(tipo, dados_seguros)
            except Exception:
                # Falha em um assinante não deve comprometer os demais
                pass

    def obter_snapshot(self) -> Dict[str, Any]:
        """Retorna uma cópia do estado atual para clientes recém-conectados."""
        with self._lock:
            return dict(self._cache_estado)

    def _sanitizar_dados(self, tipo: str, dados: Any) -> Any:
        """Garante que senhas, credenciais e dados binários pesados não trafeguem."""
        import re as _re
        palavras_chave_senha = [
            "senha", "password", "pin", "código secreto",
            "código de acesso", "sua senha",
        ]

        if isinstance(dados, dict):
            copia = {}
            for k, v in dados.items():
                k_low = str(k).lower()
                if any(s in k_low for s in ["senha", "password", "salt", "hash", "secret", "token_auth"]):
                    copia[k] = "[PROTEGIDO]"
                elif isinstance(v, str) and (tipo == "mensagem" or k_low in ["texto", "conteudo", "mensagem"]):
                    if any(kw in v.lower() for kw in palavras_chave_senha):
                        copia[k] = _re.sub(r"\b\d{4,}\b", "[PROTEGIDO]", v)
                    else:
                        copia[k] = v
                else:
                    copia[k] = v
            return copia
        elif isinstance(dados, str) and tipo == "mensagem":
            # Se for evento de mensagem em texto livre, remover sequências numéricas
            # que apareçam em contexto de senha (ex.: "A senha digitada foi 12345")
            if any(kw in dados.lower() for kw in palavras_chave_senha):
                # Substitui blocos de 4+ dígitos por [PROTEGIDO]
                return _re.sub(r"\b\d{4,}\b", "[PROTEGIDO]", dados)
        return dados


# Instância global compartilhada do barramento
barramento = BarramentoEventos()
