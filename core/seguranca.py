"""
core/seguranca.py - Proteção imutável para ações sensíveis do sistema.
Nenhuma regra criada por voz ou texto consegue sobrescrever esta segurança.
"""
from __future__ import annotations

import re
from typing import Set

# Conjunto imutável de ações e comandos restritos
ACOES_PROTEGIDAS: Set[str] = frozenset({
    "apagar_arquivo",
    "remover_arquivo",
    "sudo",
    "formatar",
    "desligar",
    "reiniciar",
    "mudar_regras",
    "mudar_codigo",
    "gerar_ferramenta",
    "remover_regra",
    "executar_terminal_critico",
})

PADROES_COMANDOS_CRITICOS = [
    r"\brm\s+-[rf]+",
    r"\bmkfs\b",
    r"\bdd\s+if=",
    r"\bsudo\b",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bchmod\s+-R\s+777\b",
]


def eh_acao_protegida(nome_acao: str) -> bool:
    """Verifica se uma ferramenta ou intenção é sensível."""
    return nome_acao.lower().strip() in ACOES_PROTEGIDAS


def comando_terminal_eh_critico(cmd: str) -> bool:
    """Verifica se um comando bash contém operações destrutivas ou de superusuário."""
    cmd_low = cmd.lower().strip()
    for padrao in PADROES_COMANDOS_CRITICOS:
        if re.search(padrao, cmd_low):
            return True
    return False
