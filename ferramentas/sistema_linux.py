"""
ferramentas/sistema_linux.py - Ferramentas de Automação e Interação com Linux Mint.
Camada com controle de permissões por categoria, diretórios permitidos e
confirmação obrigatória para operações críticas.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.auditoria import auditoria
from core.config_loader import ConfigManager
from core.seguranca import comando_terminal_eh_critico, eh_acao_protegida

PROJETO_DIR = Path(__file__).resolve().parent.parent


class ControlePermissoesLinux:
    """Valida e aplica a política de segurança do sistema operacional."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None):
        self.config_mgr = config_mgr or ConfigManager()

    def obter_regras(self) -> Dict[str, Any]:
        return self.config_mgr.obter_permissoes()

    def resolver_caminho(self, caminho_str: str) -> Path:
        """Resolve ~ e caminhos relativos de forma segura."""
        p = Path(os.path.expanduser(caminho_str)).resolve()
        return p

    def caminho_permitido(self, caminho: Path) -> bool:
        """Verifica se o caminho está em uma das pastas autorizadas."""
        regras = self.obter_regras()
        pastas = regras.get("pastas_permitidas", ["~"])
        home = Path.home().resolve()

        for p_str in pastas:
            p_auth = Path(os.path.expanduser(p_str)).resolve()
            try:
                caminho.relative_to(p_auth)
                return True
            except ValueError:
                continue

        # Por padrão restringe estritamente à pasta do usuário
        try:
            caminho.relative_to(home)
            return True
        except ValueError:
            return False

    def nivel_operacao(self, categoria: str) -> str:
        """Retorna 'autorizado', 'confirmacao' ou 'bloqueado'."""
        regras = self.obter_regras()
        ops = regras.get("operacoes", {})
        return ops.get(categoria, "confirmacao")


class FerramentasLinux:
    """Implementação real das ações de sistema permitidas."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None):
        self.config_mgr = config_mgr or ConfigManager()
        self.permissoes = ControlePermissoesLinux(self.config_mgr)

    def abrir_aplicativo(self, nome_app: str, usuario: str = "Felipe") -> Tuple[bool, str, bool]:
        """
        Abre aplicativo permitido no Linux Mint.
        Retorna: (sucesso, mensagem, precisa_confirmacao)
        """
        app_limpo = nome_app.lower().strip()
        regras = self.permissoes.obter_regras()
        apps_cfg = regras.get("aplicativos", {})

        # Dicionário de binários por apelido
        mapeamento = {
            "navegador": ["google-chrome", "firefox", "brave-browser", "chromium"],
            "terminal": ["gnome-terminal", "x-terminal-emulator", "alacritty", "xterm"],
            "arquivos": ["nemo", "nautilus", "thunar"],
            "vscode": ["code"],
            "spotify": ["spotify"],
            "calculadora": ["gnome-calculator", "kcalc"],
            "editor": ["xed", "gedit", "kate", "nano"],
        }

        binarios = mapeamento.get(app_limpo, [app_limpo])
        binario_encontrado = None
        for b in binarios:
            if shutil.which(b):
                binario_encontrado = b
                break

        if not binario_encontrado:
            return False, f"Aplicativo '{nome_app}' não foi encontrado no sistema operacional.", False

        nivel = apps_cfg.get(app_limpo, "autorizado")
        if nivel == "bloqueado":
            auditoria.registrar("app_bloqueado", {"app": nome_app}, usuario=usuario, sucesso=False)
            return False, f"O acesso ao aplicativo '{nome_app}' está bloqueado nas configurações de permissões.", False

        if nivel == "confirmacao":
            return False, f"A inicialização do aplicativo '{nome_app}' requer sua confirmação prévia.", True

        try:
            subprocess.Popen([binario_encontrado], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            auditoria.registrar("app_iniciado", {"app": binario_encontrado}, usuario=usuario, sucesso=True)
            return True, f"Aplicativo '{nome_app}' aberto com sucesso.", False
        except Exception as e:
            auditoria.registrar("app_erro", {"app": binario_encontrado, "erro": str(e)}, usuario=usuario, sucesso=False)
            return False, f"Falha ao iniciar {nome_app}: {e}", False

    def listar_diretorio(self, caminho_str: str = "~", usuario: str = "Felipe") -> Tuple[bool, Any]:
        """Lista arquivos e pastas de um diretório autorizado."""
        p = self.permissoes.resolver_caminho(caminho_str)
        if not self.permissoes.caminho_permitido(p):
            auditoria.registrar("diretorio_bloqueado", {"caminho": str(p)}, usuario=usuario, sucesso=False)
            return False, f"Acesso negado: O diretório '{caminho_str}' está fora do escopo autorizado."

        if not p.exists() or not p.is_dir():
            return False, f"O caminho '{caminho_str}' não existe ou não é uma pasta válida."

        itens = []
        try:
            for item in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:100]:
                itens.append({
                    "nome": item.name,
                    "tipo": "diretorio" if item.is_dir() else "arquivo",
                    "tamanho": item.stat().st_size if item.is_file() else 0,
                    "modificado": datetime.fromtimestamp(item.stat().st_mtime).strftime("%d/%m/%Y %H:%M"),
                })
            auditoria.registrar("listar_diretorio", {"caminho": str(p), "total": len(itens)}, usuario=usuario, sucesso=True)
            return True, itens
        except Exception as e:
            return False, f"Erro ao acessar diretório: {e}"

    def ler_arquivo(
        self, caminho_str: str, max_linhas: int = 200, usuario: str = "Felipe",
        max_bytes: int = 1_000_000,
    ) -> Tuple[bool, str]:
        """Lê texto limitado em diretório autorizado, bloqueando arquivos sensíveis."""
        p = self.permissoes.resolver_caminho(caminho_str)
        if not self.permissoes.caminho_permitido(p) or self._caminho_sensivel(p):
            return False, f"Acesso negado ao arquivo '{caminho_str}'."

        if not p.is_file():
            return False, f"Arquivo '{caminho_str}' não encontrado."

        try:
            if p.stat().st_size > max_bytes:
                return False, f"Arquivo excede o limite de leitura de {max_bytes} bytes."
            conteudo = p.read_bytes()
            if len(conteudo) > max_bytes:
                return False, f"Arquivo excede o limite de leitura de {max_bytes} bytes."
            texto = conteudo.decode("utf-8")
            if "-----BEGIN " in texto and "PRIVATE KEY-----" in texto:
                return False, "Arquivo contém uma chave privada e não foi exibido."
            texto = re.sub(
                r"(?i)\b(api[_-]?key|token|password|senha|secret|credential)\s*([:=])\s*([^\s,;]+)",
                r"\1\2[PROTEGIDO]", texto,
            )
            texto = re.sub(r"(?i)\bBearer\s+[^\s,;]+", "Bearer [PROTEGIDO]", texto)
            texto = re.sub(r"\b(?:sk-|gsk_|AIza)[A-Za-z0-9_-]{12,}\b", "[PROTEGIDO]", texto)
            linhas = texto.splitlines(keepends=True)
            truncado = len(linhas) > max_linhas
            resultado = "".join(linhas[:max_linhas])
            if truncado:
                resultado += f"\n... [Truncado nas primeiras {max_linhas} linhas]"
            auditoria.registrar("ler_arquivo", {"caminho": str(p)}, usuario=usuario, sucesso=True)
            return True, resultado
        except UnicodeDecodeError:
            return False, "O arquivo não é texto UTF-8 e não foi exibido."
        except OSError as e:
            return False, f"Erro ao ler arquivo ({type(e).__name__})."

    def escrever_arquivo(
        self, caminho_str: str, conteudo: str, usuario: str = "Felipe",
        *, confirmar_substituicao: bool = False,
    ) -> Tuple[bool, str, bool]:
        """Grava atomicamente em diretório autorizado e preserva backup sem sobrescrevê-lo."""
        p = self.permissoes.resolver_caminho(caminho_str)
        if not self.permissoes.caminho_permitido(p):
            return False, f"Acesso negado: pasta de destino não autorizada para '{caminho_str}'.", False
        if self._caminho_sensivel(p):
            return False, "A gravação de arquivos de credenciais ou chaves está bloqueada.", False
        if not isinstance(conteudo, str):
            return False, "O conteúdo precisa ser texto.", False
        if len(conteudo.encode("utf-8")) > 1_000_000:
            return False, "O arquivo excede o limite de 1 MB.", False
        if p.exists() and not p.is_file():
            return False, "O destino existe e não é um arquivo regular.", False

        nivel = self.permissoes.nivel_operacao("escrita")
        if nivel == "bloqueado":
            return False, "Operação de escrita de arquivos bloqueada nas configurações.", False
        if not confirmar_substituicao and (p.exists() or nivel == "confirmacao"):
            return False, f"Gravação em '{p.name}' requer sua confirmação.", True
        if not p.parent.is_dir():
            return False, "A pasta de destino não existe; crie e autorize a pasta antes de gravar.", False

        temporario = None
        try:
            if p.exists():
                indice = 0
                while True:
                    sufixo = ".bak" if indice == 0 else f".bak.{indice}"
                    backup = p.with_suffix(p.suffix + sufixo)
                    try:
                        fd_backup = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                        break
                    except FileExistsError:
                        indice += 1
                try:
                    with os.fdopen(fd_backup, "wb") as destino_backup, p.open("rb") as origem:
                        shutil.copyfileobj(origem, destino_backup)
                        destino_backup.flush()
                        os.fsync(destino_backup.fileno())
                    shutil.copystat(p, backup)
                except Exception:
                    try:
                        backup.unlink()
                    except OSError:
                        pass
                    raise
                modo = stat.S_IMODE(p.stat().st_mode)
            else:
                modo = 0o600
            fd, temporario = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=str(p.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as arquivo:
                arquivo.write(conteudo)
                arquivo.flush()
                os.fsync(arquivo.fileno())
            os.chmod(temporario, modo)
            os.replace(temporario, p)
            temporario = None
            try:
                fd_diretorio = os.open(p.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try:
                    os.fsync(fd_diretorio)
                finally:
                    os.close(fd_diretorio)
            except OSError:
                pass
            auditoria.registrar("escrever_arquivo", {"caminho": str(p)}, usuario=usuario, sucesso=True)
            return True, f"Arquivo '{p.name}' salvo com sucesso.", False
        except Exception as e:
            if temporario:
                try:
                    os.unlink(temporario)
                except OSError:
                    pass
            auditoria.registrar("escrever_arquivo", {"caminho": str(p), "erro": type(e).__name__}, usuario=usuario, sucesso=False)
            return False, f"Erro ao escrever arquivo ({type(e).__name__}).", False

    @staticmethod
    def _caminho_sensivel(caminho: Path) -> bool:
        componentes = [parte.lower() for parte in caminho.parts]
        nome = caminho.name.lower()
        return (
            any(parte in {".ssh", ".aws", ".gnupg", ".kube"} for parte in componentes)
            or nome == ".env" or nome.startswith(".env.")
            or any(termo in nome for termo in (
                "credential", "secret", "token", "password", "passwd", "shadow", "keystore", "wallet"
            ))
            or caminho.suffix.lower() in {".pem", ".key", ".p12", ".pfx", ".jks", ".asc", ".gpg", ".age"}
        )

    def obter_status_hardware(self) -> Dict[str, Any]:
        """Consulta métricas reais de hardware do sistema Linux."""
        import psutil
        cpu = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory()
        disco = psutil.disk_usage(str(Path.home()))

        info: Dict[str, Any] = {
            "cpu_percent": cpu,
            "ram_percent": ram.percent,
            "ram_usada_gb": round((ram.total - ram.available) / (1024**3), 2),
            "ram_total_gb": round(ram.total / (1024**3), 2),
            "disco_percent": disco.percent,
            "disco_livre_gb": round(disco.free / (1024**3), 2),
            "timestamp": datetime.now().strftime("%H:%M:%S"),
        }

        # Bateria se laptop
        try:
            bateria = psutil.sensors_battery()
            if bateria:
                info["bateria_percent"] = round(bateria.percent)
                info["bateria_conectada"] = bateria.power_plugged
        except Exception:
            pass

        return info

    def obter_processos(self, limite: int = 15) -> List[Dict[str, Any]]:
        """Lista os processos ativos mais relevantes em consumo de CPU/RAM."""
        import psutil
        procs = []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "username"]):
            try:
                info = p.info
                if info.get("name"):
                    procs.append({
                        "pid": info["pid"],
                        "nome": info["name"],
                        "cpu": round(info.get("cpu_percent") or 0.0, 1),
                        "ram": round(info.get("memory_percent") or 0.0, 1),
                        "usuario": info.get("username", ""),
                    })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        procs.sort(key=lambda x: (x["cpu"], x["ram"]), reverse=True)
        return procs[:limite]


ferramentas_linux = FerramentasLinux()
