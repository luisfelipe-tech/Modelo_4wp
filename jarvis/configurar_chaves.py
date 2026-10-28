"""
jarvis/configurar_chaves.py - Assistente interativo para configuração de chaves de API.
Grava chaves no .env com permissão 600 e testa cada provedor com chamada mínima.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Dict, Optional

import requests
from dotenv import dotenv_values

from core.config_loader import ConfigManager

PROJETO_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = PROJETO_DIR / ".env"


def testar_chave_provedor(provedor: str, base_url: str, modelo: str, chave: str) -> bool:
    """Testa a chave com uma chamada HTTP mínima."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {chave}",
    }
    payload = {
        "model": modelo,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 5,
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=8.0)
        return r.status_code == 200
    except Exception:
        return False


def gravar_chave_env(nome_var: str, valor: str) -> None:
    """Grava ou atualiza uma variável no arquivo .env com permissões restritas (600)."""
    env_dados: Dict[str, str] = {}
    if ENV_PATH.exists():
        env_dados = {k: v or "" for k, v in dotenv_values(ENV_PATH).items()}

    env_dados[nome_var] = valor.strip()

    linhas = [f"{k}={v}" for k, v in env_dados.items()]
    fd = os.open(ENV_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")


def assistente_interativo(provedor_alvo: Optional[str] = None) -> None:
    print("=" * 60)
    print("  🔑 J.A.R.V.I.S. - Assistente de Configuração de Chaves de API")
    print("=" * 60)
    print("Nota: As chaves são gravadas em .env com permissão 600.")
    print("O Jarvis funciona 100% offline se você preferir não configurar chaves agora.\n")

    cfg_mgr = ConfigManager()
    cfg_modelos = cfg_mgr.carregar_yaml("modelos.yaml", {})
    provedores = cfg_modelos.get("provedores", {})

    valores_atuais = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}

    for chave_prov, info in provedores.items():
        if chave_prov == "ollama":
            continue

        if provedor_alvo and provedor_alvo.lower() not in chave_prov.lower():
            continue

        nome = info.get("nome", chave_prov)
        env_key = info.get("env_key")
        signup_url = info.get("signup_url")
        base_url = info.get("base_url")
        modelo = info.get("modelo_padrao")

        print(f"\n--- {nome} ---")
        print(f"Obtenha sua chave gratuita em: {signup_url}")
        atual = valores_atuais.get(env_key, "")
        if atual:
            print(f"Status atual: Chave já cadastrada (terminada em ...{atual[-4:]})")
        else:
            print("Status atual: Nenhuma chave configurada")

        nova_chave = input(f"Cole a chave para {env_key} (ou pressione Enter para pular): ").strip()
        if not nova_chave:
            print("Nenhuma alteração feita para este provedor.")
            continue

        print("Testando a chave com uma requisição mínima...")
        ok = testar_chave_provedor(chave_prov, base_url, modelo, nova_chave)
        if ok:
            print("✅ Chave válida e funcional!")
            gravar_chave_env(env_key, nova_chave)
            print(f"Salvo em {ENV_PATH.name} com sucesso.")
        else:
            print("⚠️ A requisição de teste falhou ou a chave é inválida.")
            salvar_mesmo = input("Deseja salvar a chave mesmo assim? (s/n): ").strip().lower()
            if salvar_mesmo in ["s", "sim"]:
                gravar_chave_env(env_key, nova_chave)
                print(f"Chave salva em {ENV_PATH.name}.")

    print("\nConfiguração concluída, senhor.")


if __name__ == "__main__":
    alvo = sys.argv[1] if len(sys.argv) > 1 else None
    assistente_interativo(alvo)
