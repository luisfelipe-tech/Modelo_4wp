"""
core/classificador_modo.py - Classifica comandos em Modo Direto ou Modo Consultivo,
respeitando a configuração persistida em config/modo.yaml e comandos por voz.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional, Tuple

from core.config_loader import ConfigManager


class ClassificadorModo:
    """Gerencia a escolha entre execução Direta e Consultiva."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None):
        self.config_mgr = config_mgr or ConfigManager()

    def processar_comando_configuracao(self, texto: str) -> Optional[Tuple[str, str]]:
        """
        Detecta e aplica alterações de modo por voz/texto.
        Ex: 'modo consultivo sempre', 'execute direto sem perguntar', 'volte ao automatico'.
        """
        texto_norm = texto.lower().strip()
        t = self.config_mgr.obter_personalidade().get("tratamento", "senhor")

        if any(c in texto_norm for c in ["modo consultivo sempre", "sempre consultivo", "ativar modo consultivo"]):
            cfg = self.config_mgr.obter_modo()
            cfg["modo"] = "consultivo"
            self.config_mgr.salvar_modo(cfg)
            return "consultivo", f"Modo consultivo ativado permanentemente, {t}. Apresentarei planos antes de cada tarefa complexa."

        if any(c in texto_norm for c in ["execute direto sem perguntar", "modo direto sempre", "sempre direto"]):
            cfg = self.config_mgr.obter_modo()
            cfg["modo"] = "direto"
            self.config_mgr.salvar_modo(cfg)
            return "direto", f"Modo direto ativado, {t}. Executarei ações imediatamente sempre que possível."

        if any(c in texto_norm for c in ["volte ao automatico", "modo automatico", "voltar para o automatico"]):
            cfg = self.config_mgr.obter_modo()
            cfg["modo"] = "auto"
            self.config_mgr.salvar_modo(cfg)
            return "auto", f"Modo automático restabelecido, {t}. Avaliarei a complexidade de cada solicitação."

        return None

    def classificar(self, texto: str) -> str:
        """Retorna 'direto' ou 'consultivo' com base na regra ativa e complexidade."""
        cfg = self.config_mgr.obter_modo()
        modo_definido = cfg.get("modo", "auto")

        if modo_definido in ["direto", "consultivo"]:
            return modo_definido

        # Modo 'auto': classificar complexidade
        texto_norm = unicodedata.normalize("NFKD", texto.lower())
        texto_norm = "".join(c for c in texto_norm if not unicodedata.combining(c))

        termos_software = (
            "software", "aplicativo", "aplicacao", "sistema", "programa", "codigo",
            "api", "backend", "frontend", "interface", "projeto", "desenvolvimento",
            "desenvolver", "implementar", "requisito", "requisitos", "refatorar",
        )
        especificacao_extensa = len(texto_norm.split()) >= 80 or len(texto_norm) >= 900
        if especificacao_extensa and any(termo in texto_norm for termo in termos_software):
            return "direto"

        # Indicadores claros de tarefa complexa (consultivo)
        palavras_consultivas = [
            "crie um script", "crie um arquivo", "organize meus arquivos",
            "gere codigo", "escreva um programa", "faca um backup",
            "instale", "configure o sistema", "refatore", "analise o projeto",
            "apague", "remova", "delete", "limpe a pasta", "execute o comando",
        ]
        if any(p in texto_norm for p in palavras_consultivas):
            return "consultivo"

        # Se tiver mais de 10 palavras ou conjunções de múltiplas etapas ("e depois", "em seguida")
        if " e depois " in texto_norm or " em seguida " in texto_norm or len(texto_norm.split()) > 12:
            return "consultivo"

        return "direto"
