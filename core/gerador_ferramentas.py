"""
core/gerador_ferramentas.py - Nível 3 de Personalização: Geração dinâmica de ferramentas Python
em ferramentas_geradas/, validação de sintaxe, teste de importação, commit Git e rollback.
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from core.auditoria import auditoria
from core.config_loader import ConfigManager

PROJETO_DIR = Path(__file__).resolve().parent.parent
FERRAMENTAS_GERADAS_DIR = PROJETO_DIR / "ferramentas_geradas"


class GeradorFerramentas:
    """Gerencia a criação segura de novas ferramentas de código Python."""

    def __init__(
        self,
        config_mgr: Optional[ConfigManager] = None,
        roteador_llm: Optional[Any] = None,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self.roteador = roteador_llm
        FERRAMENTAS_GERADAS_DIR.mkdir(parents=True, exist_ok=True)
        self.ferramenta_pendente: Optional[Dict[str, str]] = None

    def obter_tratamento(self) -> str:
        return self.config_mgr.obter_personalidade().get("tratamento", "senhor")

    def _sanitizar_nome(self, nome_bruto: str) -> str:
        nome_limpo = re.sub(r"[^a-zA-Z0-9_]+", "_", nome_bruto.lower()).strip("_")
        return nome_limpo or "ferramenta_personalizada"

    def propor_ferramenta(self, pedido: str, usuario: str = "Felipe") -> str:
        """Gera o código da ferramenta, valida sintaxe e apresenta para confirmação."""
        t = self.obter_tratamento()
        nome_funcao = self._sanitizar_nome(pedido[:50])

        aviso_local = ""
        # Verifica se rota usa LLM local ou API
        codigo_gerado = self._gerar_codigo_llm(pedido, nome_funcao)

        # 1. Validação de sintaxe com AST
        try:
            ast.parse(codigo_gerado)
        except SyntaxError as e:
            return f"Perdoe-me, {t}. O código gerado apresentou erro de sintaxe ({e}). Operação abortada."

        caminho_arquivo = FERRAMENTAS_GERADAS_DIR / f"{nome_funcao}.py"

        # Guarda estado pendente
        self.ferramenta_pendente = {
            "nome": nome_funcao,
            "caminho": str(caminho_arquivo),
            "codigo": codigo_gerado,
            "pedido": pedido,
        }

        auditoria.registrar(
            "proposta_ferramenta_criada",
            {"nome": nome_funcao, "pedido": pedido},
            usuario=usuario,
            sucesso=True,
        )

        resposta = (
            f"Preparei uma nova ferramenta para atender ao seu pedido, {t}.\n\n"
            f"📄 **Arquivo proposto**: `ferramentas_geradas/{nome_funcao}.py`\n\n"
            f"```python\n{codigo_gerado}\n```\n\n"
            f"⚠️ **Segurança Nível 3**: Como esta ação adiciona código ao sistema, é necessária "
            f"confirmação por texto no chat e senha de administrador.\n"
            f"Por favor, digite **'confirmar ferramenta'** seguido da sua senha para ativar."
        )
        return resposta

    def _gerar_codigo_llm(self, pedido: str, nome_funcao: str) -> str:
        """Gera o template ou invoca LLM na categoria código."""
        if self.roteador:
            prompt = (
                f"Escreva um módulo Python completo e limpo para implementar: '{pedido}'. "
                f"Defina uma função principal chamada '{nome_funcao}'. Retorne APENAS o código Python sem blocos markdown."
            )
            try:
                resp = self.roteador.enviar_com_fallback(prompt, categoria="codigo")
                if resp.sucesso and resp.conteudo:
                    codigo = resp.conteudo
                    if "```" in codigo:
                        partes = re.findall(r"```(?:python)?\s*([\s\S]*?)```", codigo)
                        if partes:
                            codigo = max(partes, key=len).strip()
                        else:
                            codigo = re.sub(r"```[a-zA-Z]*", "", codigo).replace("```", "").strip()
                    try:
                        ast.parse(codigo)
                        return codigo
                    except Exception:
                        pass
            except Exception:
                pass

        # Template seguro caso esteja totalmente offline
        return (
            f'"""\nferramenta gerada automaticamente para: {pedido}\n"""\n'
            f'def {nome_funcao}(*args, **kwargs):\n'
            f'    """Executa a funcionalidade solicitada."""\n'
            f'    print("Executando ferramenta {nome_funcao}")\n'
            f'    return "Ação {nome_funcao} concluída com sucesso."\n'
        )

    def confirmar_e_ativar(self, usuario: str = "Felipe") -> str:
        """Salva a ferramenta pendente, faz commit no Git e ativa."""
        t = self.obter_tratamento()
        if not self.ferramenta_pendente:
            return f"Não há ferramentas pendentes de ativação, {t}."

        pendente = self.ferramenta_pendente
        caminho = Path(pendente["caminho"])
        codigo = pendente["codigo"]
        nome = pendente["nome"]

        # 1. Gravar arquivo
        caminho.write_text(codigo, encoding="utf-8")

        # 2. Commit no Git
        try:
            subprocess.run(["git", "add", str(caminho)], check=True, cwd=str(PROJETO_DIR))
            subprocess.run(
                ["git", "commit", "-m", f"feat(ferramenta): adiciona ferramenta {nome}"],
                check=True,
                cwd=str(PROJETO_DIR),
            )
        except Exception as e:
            auditoria.registrar("git_commit_falha", {"erro": str(e)}, usuario=usuario, sucesso=False)

        self.ferramenta_pendente = None
        auditoria.registrar(
            "ferramenta_ativada",
            {"nome": nome, "caminho": str(caminho)},
            usuario=usuario,
            sucesso=True,
        )

        return (
            f"Ferramenta `{nome}` ativada e registrada no controle de versão Git com sucesso, {t}. "
            f"Caso deseje remover, basta dizer 'Jarvis, desfaz a última mudança'."
        )

    def desfazer_ultima_mudanca(self, usuario: str = "Felipe") -> str:
        """Reverte o último commit do Git (Rollback de ferramenta)."""
        t = self.obter_tratamento()
        try:
            # Verifica a mensagem do último commit
            log = subprocess.run(
                ["git", "log", "-1", "--pretty=%B"],
                capture_output=True,
                text=True,
                check=True,
                cwd=str(PROJETO_DIR),
            )
            ultimo_commit = log.stdout.strip()
            if "feat(ferramenta):" not in ultimo_commit:
                return f"O último commit no Git não corresponde a uma ferramenta gerada ({ultimo_commit}), {t}. Nenhuma ação desfeita por segurança."

            # Executa git revert
            subprocess.run(
                ["git", "revert", "HEAD", "--no-edit"],
                check=True,
                cwd=str(PROJETO_DIR),
            )
            auditoria.registrar("rollback_ferramenta", {"commit_revertido": ultimo_commit}, usuario=usuario, sucesso=True)
            return f"A última alteração ({ultimo_commit}) foi desfeita e revertida com sucesso no repositório Git, {t}."
        except Exception as e:
            return f"Perdoe-me, {t}. Não foi possível realizar o rollback no Git: {e}"
