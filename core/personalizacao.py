"""
core/personalizacao.py - Gerenciamento de Personalização por Voz Nível 1 (Regras) e Nível 2 (Macros),
além de alteração dinâmica do tratamento e frases em config/.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.auditoria import auditoria
from core.config_loader import ConfigManager


class GerenciadorPersonalizacao:
    """Implementa Nível 1 (Regras dinâmicas) e Nível 2 (Macros compostas)."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None):
        self.config_mgr = config_mgr or ConfigManager()

    def obter_tratamento(self) -> str:
        return self.config_mgr.obter_personalidade().get("tratamento", "senhor")

    # =========================================================================
    # NÍVEL 1: REGRAS ("a partir de agora...", "nunca faça X", "esquece regra")
    # =========================================================================
    def salvar_regra(self, regra_texto: str, usuario: str = "Felipe") -> str:
        regras = self.config_mgr.obter_regras()
        nova_regra = {
            "id": len(regras) + 1,
            "data": datetime.now().isoformat(),
            "regra": regra_texto.strip(),
            "ativa": True,
        }
        regras.append(nova_regra)
        self.config_mgr.salvar_regras(regras)
        auditoria.registrar("regra_salva", nova_regra, usuario=usuario, sucesso=True)
        t = self.obter_tratamento()
        return f"Regra registrada, {t}: '{regra_texto}'. Ela já está incorporada ao meu raciocínio."

    def listar_regras(self) -> str:
        regras = self.config_mgr.obter_regras()
        ativas = [r for r in regras if r.get("ativa", True)]
        t = self.obter_tratamento()
        if not ativas:
            return f"Não há regras personalizadas ativas no momento, {t}."
        linhas = [f"• [{r.get('id')}] {r.get('regra')}" for r in ativas]
        return f"Regras ativas no sistema, {t}:\n" + "\n".join(linhas)

    def remover_regra(self, termo: str, usuario: str = "Felipe") -> str:
        regras = self.config_mgr.obter_regras()
        removida = False
        t = self.obter_tratamento()
        for r in regras:
            if termo.isdigit() and r.get("id") == int(termo):
                r["ativa"] = False
                removida = True
                break
            elif termo.lower() in r.get("regra", "").lower():
                r["ativa"] = False
                removida = True
                break

        if removida:
            self.config_mgr.salvar_regras(regras)
            auditoria.registrar("regra_removida", {"termo": termo}, usuario=usuario, sucesso=True)
            return f"Regra desativada com sucesso, {t}."
        return f"Não encontrei nenhuma regra correspondente a '{termo}', {t}."

    # =========================================================================
    # NÍVEL 2: MACROS ("cria o comando 'modo foco': ...")
    # =========================================================================
    def criar_macro(self, nome: str, comandos: List[str], usuario: str = "Felipe") -> str:
        macros = self.config_mgr.obter_macros()
        nome_chave = nome.lower().strip()
        macros[nome_chave] = {
            "nome": nome,
            "criada_em": datetime.now().isoformat(),
            "comandos": [c.strip() for c in comandos if c.strip()],
        }
        self.config_mgr.salvar_macros(macros)
        auditoria.registrar("macro_criada", {"nome": nome, "passos": comandos}, usuario=usuario, sucesso=True)
        t = self.obter_tratamento()
        return f"Macro '{nome}' configurada com {len(comandos)} comandos, {t}."

    def listar_macros(self) -> str:
        macros = self.config_mgr.obter_macros()
        t = self.obter_tratamento()
        if not macros:
            return f"Nenhuma macro registrada até o momento, {t}."
        linhas = []
        for chave, m in macros.items():
            passos = " -> ".join(m.get("comandos", []))
            linhas.append(f"• **{m.get('nome', chave)}**: {passos}")
        return f"Macros disponíveis, {t}:\n" + "\n".join(linhas)

    def obter_comandos_macro(self, texto: str) -> Optional[List[str]]:
        """Verifica se o comando corresponde ao acionamento de uma macro cadastrada."""
        macros = self.config_mgr.obter_macros()
        texto_norm = texto.lower().strip()
        # Remove prefixo "executar" se houver
        alvo = re.sub(r"^(?:jarvis\s+)?(?:executar?\s+|modo\s+)?", "", texto_norm).strip()
        
        for chave, info in macros.items():
            if chave in texto_norm or chave == alvo:
                return info.get("comandos", [])
        return None

    # =========================================================================
    # CONFIGURAÇÃO DE PERSONALIDADE POR VOZ ("me chame de chefe")
    # =========================================================================
    def alterar_tratamento(self, novo_tratamento: str, usuario: str = "Felipe") -> str:
        p = self.config_mgr.obter_personalidade()
        antigo = p.get("tratamento", "senhor")
        p["tratamento"] = novo_tratamento.strip()
        self.config_mgr.salvar_personalidade(p)
        auditoria.registrar("tratamento_alterado", {"antigo": antigo, "novo": novo_tratamento}, usuario=usuario, sucesso=True)
        return f"Entendido, {novo_tratamento}. A partir de agora irei tratá-lo por {novo_tratamento}."

    # =========================================================================
    # PROCESSAMENTO CENTRAL DE PERSONALIZAÇÃO
    # =========================================================================
    def processar_personalizacao(self, texto: str, usuario: str = "Felipe") -> Optional[str]:
        texto_norm = texto.lower().strip()

        # 1. Alterar tratamento: "me chame de chefe", "me chame de patrão"
        m_trat = re.search(r"\bme\s+chame\s+de\s+([a-zA-Zá-úÁ-Ú]+)\b", texto_norm)
        if m_trat:
            novo = m_trat.group(1).strip()
            return self.alterar_tratamento(novo, usuario=usuario)

        # 2. Criar regra (Nível 1)
        m_regra = re.search(r"^(?:jarvis\s+)?(?:a\s+partir\s+de\s+agora|sempre\s+que|nunca\s+faca|lembre\s+se\s+de\s+que)\s+(.+)$", texto_norm)
        if m_regra:
            return self.salvar_regra(texto.strip(), usuario=usuario)

        if "listar regras" in texto_norm or "quais sao as minhas regras" in texto_norm:
            return self.listar_regras()

        m_rem = re.search(r"\b(?:esquece[r]?|remover?|apagar?)\s+(?:a\s+)?regra\s+(.+)$", texto_norm)
        if m_rem:
            return self.remover_regra(m_rem.group(1).strip(), usuario=usuario)

        # 3. Criar macro (Nível 2): "cria o comando 'modo foco': volume em 30%, abrir spotify"
        m_macro = re.search(r"\b(?:cria|criar?)\s+(?:o\s+comando|a\s+macro)\s+['\"]?([^'\":]+)['\"]?\s*:\s*(.+)$", texto, re.IGNORECASE)
        if m_macro:
            nome = m_macro.group(1).strip()
            passos_brutos = m_macro.group(2).split(",")
            passos = [p.strip() for p in passos_brutos if p.strip()]
            return self.criar_macro(nome, passos, usuario=usuario)

        if "listar macros" in texto_norm or "quais sao as macros" in texto_norm:
            return self.listar_macros()

        return None
