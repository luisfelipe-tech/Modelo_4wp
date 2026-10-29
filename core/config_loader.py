"""
core/config_loader.py - Gerenciador centralizado de configurações do Jarvis.
Lê e atualiza arquivos em config/ com tolerância a falhas.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


class ConfigManager:
    """Gerencia acesso e persistência das configurações do sistema."""

    def __init__(self, config_dir: Optional[Path] = None):
        self.config_dir = config_dir or CONFIG_DIR
        self.config_dir.mkdir(parents=True, exist_ok=True)

    def _caminho(self, nome: str) -> Path:
        return self.config_dir / nome

    def carregar_yaml(self, nome: str, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        p = self._caminho(nome)
        if not p.exists():
            return default or {}
        try:
            with open(p, "r", encoding="utf-8") as f:
                dados = yaml.safe_load(f)
                return dados if isinstance(dados, dict) else (default or {})
        except Exception:
            return default or {}

    def salvar_yaml(self, nome: str, dados: Dict[str, Any]) -> None:
        p = self._caminho(nome)
        with open(p, "w", encoding="utf-8") as f:
            yaml.safe_dump(dados, f, allow_unicode=True, default_flow_style=False)

    def carregar_json(self, nome: str, default: Any = None) -> Any:
        p = self._caminho(nome)
        if not p.exists():
            return default if default is not None else {}
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default if default is not None else {}

    def salvar_json(self, nome: str, dados: Any) -> None:
        p = self._caminho(nome)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)

    # Métodos de conveniência
    def obter_personalidade(self) -> Dict[str, Any]:
        return self.carregar_yaml("personalidade.yaml")

    def salvar_personalidade(self, dados: Dict[str, Any]) -> None:
        self.salvar_yaml("personalidade.yaml", dados)

    def obter_modo(self) -> Dict[str, Any]:
        return self.carregar_yaml("modo.yaml", {"modo": "auto"})

    def salvar_modo(self, dados: Dict[str, Any]) -> None:
        self.salvar_yaml("modo.yaml", dados)

    def obter_voz(self) -> Dict[str, Any]:
        return self.carregar_yaml("voz.yaml", {})

    def salvar_voz(self, dados: Dict[str, Any]) -> None:
        self.salvar_yaml("voz.yaml", dados)

    def obter_modelos(self) -> Dict[str, Any]:
        return self.carregar_yaml("modelos.yaml", {})

    def salvar_modelos(self, dados: Dict[str, Any]) -> None:
        self.salvar_yaml("modelos.yaml", dados)

    def obter_permissoes(self) -> Dict[str, Any]:
        padrao = {
            "nivel_padrao": "autorizado",
            "aplicativos": {
                "navegador": "autorizado",
                "terminal": "confirmacao",
                "arquivos": "autorizado",
                "vscode": "autorizado",
                "spotify": "autorizado",
                "calculadora": "autorizado",
                "editor": "autorizado",
            },
            "pastas_permitidas": [
                "~",
                "~/Documentos",
                "~/Downloads",
                "~/Imagens",
                "~/Documentos/Javis",
            ],
            "operacoes": {
                "leitura": "autorizado",
                "escrita": "autorizado",
                "exclusao": "confirmacao",
                "administracao": "confirmacao",
                "instalacao": "confirmacao",
            },
        }
        return self.carregar_yaml("permissoes.yaml", padrao)

    def salvar_permissoes(self, dados: Dict[str, Any]) -> None:
        self.salvar_yaml("permissoes.yaml", dados)

    def obter_pesquisa(self) -> Dict[str, Any]:
        padrao = {
            "exibir_imagens_automatico": True,
            "max_imagens": 6,
            "max_resultados_web": 4,
            "provedor": "duckduckgo",
        }
        return self.carregar_yaml("pesquisa.yaml", padrao)

    def salvar_pesquisa(self, dados: Dict[str, Any]) -> None:
        self.salvar_yaml("pesquisa.yaml", dados)

    def obter_regras(self) -> List[Dict[str, Any]]:
        dados = self.carregar_json("regras.json", [])
        return dados if isinstance(dados, list) else []

    def salvar_regras(self, regras: List[Dict[str, Any]]) -> None:
        self.salvar_json("regras.json", regras)

    def obter_macros(self) -> Dict[str, Any]:
        dados = self.carregar_json("macros.json", {})
        return dados if isinstance(dados, dict) else {}

    def salvar_macros(self, macros: Dict[str, Any]) -> None:
        self.salvar_json("macros.json", macros)

    def obter_interface(self) -> Dict[str, Any]:
        return self.carregar_yaml("interface.yaml", {"cor_base": "laranja", "matiz_graus": 28, "modo_janela": "compacto"})

    def salvar_interface(self, dados: Dict[str, Any]) -> None:
        self.salvar_yaml("interface.yaml", dados)
