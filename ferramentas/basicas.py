"""
ferramentas/basicas.py - Ferramentas de sistema, arquivos, terminal, lembretes e web.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.auditoria import auditoria
from core.seguranca import comando_terminal_eh_critico, eh_acao_protegida

PASTAS_PERMITIDAS = [
    Path.home(),
    Path.home() / "Documentos",
    Path.home() / "Downloads",
    Path.home() / "Imagens",
    Path.home() / "Desktop",
    Path.home() / "Área de Trabalho",
]

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def obter_caminho_lembretes() -> Path:
    caminho_env = os.environ.get("JARVIS_LEMBRETES_PATH")
    if caminho_env:
        return Path(caminho_env)
    return CONFIG_DIR / "lembretes.json"


LEMBRETES_FILE = obter_caminho_lembretes()


def _caminho_seguro(caminho_str: str) -> Path:
    p = Path(os.path.expanduser(caminho_str)).resolve()
    # Verifica se está contido na home do usuário
    home = Path.home().resolve()
    try:
        p.relative_to(home)
    except ValueError:
        raise PermissionError(f"Acesso fora da pasta do usuário não permitido: {p}")
    return p


class FerramentasBasicas:
    """Conjunto de ferramentas executáveis pelo Agente."""

    @staticmethod
    def listar_arquivos(caminho_dir: str = "~") -> List[str]:
        p = _caminho_seguro(caminho_dir)
        if not p.is_dir():
            return [f"Erro: {p} não é um diretório."]
        itens = []
        for item in p.iterdir():
            tipo = "dir" if item.is_dir() else "arq"
            itens.append(f"[{tipo}] {item.name}")
        return itens[:50]

    @staticmethod
    def criar_arquivo(caminho_str: str, conteudo: str) -> str:
        p = _caminho_seguro(caminho_str)
        p.parent.mkdir(parents=True, exist_ok=True)
        # Se arquivo já existe, cria backup
        if p.exists():
            backup = p.with_suffix(p.suffix + ".bak")
            shutil.copy2(p, backup)
        p.write_text(conteudo, encoding="utf-8")
        return f"Arquivo criado em {p} com sucesso."

    @staticmethod
    def mover_arquivo(origem_str: str, destino_str: str) -> str:
        orig = _caminho_seguro(origem_str)
        dest = _caminho_seguro(destino_str)
        if not orig.exists():
            return f"Erro: origem {orig} não existe."
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(orig), str(dest))
        return f"Arquivo movido de {orig.name} para {dest}."

    @staticmethod
    def apagar_arquivo(caminho_str: str) -> str:
        """Ação protegida: move para a lixeira em vez de remover definitivamente."""
        p = _caminho_seguro(caminho_str)
        if not p.exists():
            return f"Arquivo {p.name} não encontrado."
        lixeira = Path.home() / ".local" / "share" / "Trash" / "files"
        lixeira.mkdir(parents=True, exist_ok=True)
        destino_lixeira = lixeira / p.name
        shutil.move(str(p), str(destino_lixeira))
        return f"Arquivo movido para a lixeira: {destino_lixeira}"

    @staticmethod
    def executar_terminal(comando: str) -> str:
        """Executa comando permitido no terminal."""
        if comando_terminal_eh_critico(comando):
            raise PermissionError("Comando de terminal crítico exige confirmação e senha.")
        try:
            res = subprocess.run(
                comando,
                shell=True,
                capture_output=True,
                text=True,
                timeout=20.0,
                cwd=str(Path.home()),
            )
            out = res.stdout.strip() or res.stderr.strip()
            return out[:1000] if out else "Comando concluído sem retorno de texto."
        except subprocess.TimeoutExpired:
            return "Erro: O comando atingiu o tempo limite de 20 segundos."
        except Exception as e:
            return f"Falha na execução: {e}"

    @staticmethod
    def salvar_lembrete(texto: str) -> str:
        arq = obter_caminho_lembretes()
        arq.parent.mkdir(parents=True, exist_ok=True)
        lembretes = []
        if arq.exists():
            try:
                lembretes = json.loads(arq.read_text(encoding="utf-8"))
            except Exception:
                lembretes = []
        novo = {
            "id": len(lembretes) + 1,
            "data": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "texto": texto,
        }
        lembretes.append(novo)
        arq.write_text(json.dumps(lembretes, indent=2, ensure_ascii=False), encoding="utf-8")
        return f"Lembrete salvo: '{texto}'"

    @staticmethod
    def listar_lembretes() -> str:
        arq = obter_caminho_lembretes()
        if not arq.exists():
            return "Nenhum lembrete registrado."
        try:
            lembretes = json.loads(arq.read_text(encoding="utf-8"))
            if not lembretes:
                return "Nenhum lembrete registrado."
            linhas = [f"- [{l.get('id')}] ({l.get('data')}): {l.get('texto')}" for l in lembretes]
            return "Lembretes registrados:\n" + "\n".join(linhas)
        except Exception:
            return "Nenhum lembrete registrado."

    @staticmethod
    def data_e_hora() -> str:
        agora = datetime.now()
        dias = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
        dia_sem = dias[agora.weekday()]
        return f"Hoje é {dia_sem}, {agora.strftime('%d/%m/%Y')} e agora são {agora.strftime('%H:%M')}."

    @staticmethod
    def buscar_web(consulta: str, max_resultados: int = 3) -> Optional[str]:
        """
        Busca na web (DuckDuckGo HTML, sem dependências). Devolve o texto dos primeiros
        resultados ou None se a busca falhou / não achou nada — quem chama decide o que dizer.
        """
        import html
        import re
        import urllib.parse
        import urllib.request
        try:
            termo = urllib.parse.quote_plus(consulta)
            url = f"https://html.duckduckgo.com/html/?q={termo}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                conteudo = resp.read().decode("utf-8", errors="ignore")
        except Exception as e:
            print(f"[Jarvis] Busca na web falhou: {e}")
            return None
        snippets = re.findall(r'<a class="result__snippet[^>]*>(.*?)</a>', conteudo, re.DOTALL)
        limpos = []
        for sn in snippets:
            txt = html.unescape(re.sub(r"<[^>]+>", "", sn)).strip()
            if txt:
                limpos.append(txt)
            if len(limpos) >= max_resultados:
                break
        return "\n".join(f"- {t}" for t in limpos) if limpos else None

    @staticmethod
    def pesquisar_web(consulta: str) -> str:
        """Versão em texto pronto para falar (mantida por compatibilidade)."""
        resultado = FerramentasBasicas.buscar_web(consulta, max_resultados=1)
        if resultado is None:
            return f"Não foi possível obter dados da web para '{consulta}' no momento."
        return f"Resultado da busca para '{consulta}': {resultado.lstrip('- ').strip()}"
