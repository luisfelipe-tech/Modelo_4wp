"""Registro tipado de extensões confiáveis; não importa código descoberto em disco."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from core.auditoria import auditoria


_ID = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_PERMISSOES_VALIDAS = {"leitura", "escrita", "exclusao", "administracao", "rede", "microfone", "reproducao_audio"}


class ErroExtensao(ValueError):
    pass


class RegistroExtensoes:
    """Metadados, dependências e dispatch com autorização explícita."""

    def __init__(self, raiz_projeto: Optional[Path] = None):
        self.raiz_projeto = Path(raiz_projeto or Path(__file__).resolve().parent.parent).resolve()
        self._lock = threading.RLock()
        self._itens: Dict[str, Dict[str, Any]] = {}

    def registrar(self, manifesto: Dict[str, Any], ferramentas: Dict[str, Callable[..., Any]]) -> Dict[str, Any]:
        if not isinstance(manifesto, dict):
            raise ErroExtensao("O manifesto da extensão precisa ser um objeto.")
        identificador = str(manifesto.get("id") or "")
        nome = str(manifesto.get("nome") or "").strip()
        ferramentas_declaradas = manifesto.get("ferramentas")
        permissoes = manifesto.get("permissoes", [])
        dependencias = manifesto.get("dependencias", [])
        configuracoes = manifesto.get("configuracoes", {})
        testes = manifesto.get("testes", [])
        if not _ID.fullmatch(identificador) or not nome:
            raise ErroExtensao("ID e nome válidos são obrigatórios.")
        if not isinstance(ferramentas_declaradas, list) or not ferramentas_declaradas:
            raise ErroExtensao("Declare ao menos uma ferramenta.")
        if not isinstance(permissoes, list) or set(permissoes) - _PERMISSOES_VALIDAS:
            raise ErroExtensao("A extensão declarou uma permissão desconhecida.")
        if not isinstance(dependencias, list) or not all(isinstance(x, str) for x in dependencias):
            raise ErroExtensao("Dependências devem ser nomes de módulos Python.")
        if not isinstance(configuracoes, dict) or not isinstance(testes, list):
            raise ErroExtensao("Configurações e testes têm formato inválido.")
        nomes_ferramentas = [str(item.get("id") or "") for item in ferramentas_declaradas if isinstance(item, dict)]
        if len(nomes_ferramentas) != len(ferramentas_declaradas) or len(set(nomes_ferramentas)) != len(nomes_ferramentas):
            raise ErroExtensao("Cada ferramenta precisa ter um ID único.")
        if set(nomes_ferramentas) != set(ferramentas) or not all(callable(fn) for fn in ferramentas.values()):
            raise ErroExtensao("Handlers precisam corresponder exatamente às ferramentas declaradas.")
        normalizado = {
            "id": identificador, "nome": nome,
            "finalidade": str(manifesto.get("finalidade") or "").strip(),
            "ferramentas": ferramentas_declaradas,
            "permissoes": sorted(set(permissoes)),
            "dependencias": list(dict.fromkeys(dependencias)),
            "configuracoes": configuracoes,
            "testes": [str(t) for t in testes],
        }
        with self._lock:
            if identificador in self._itens:
                raise ErroExtensao("Já existe uma extensão com este ID.")
            self._itens[identificador] = {"manifesto": normalizado, "handlers": dict(ferramentas)}
        auditoria.registrar("extensao_registrada", {"id": identificador, "ferramentas": nomes_ferramentas})
        return normalizado

    def registrar_processo_isolado(self, manifesto: Dict[str, Any], arquivo_worker: Path) -> Dict[str, Any]:
        """Registra um worker declarado pelo integrador sem importá-lo no processo do HUD.

        O worker recebe JSON por stdin e devolve um único valor JSON por stdout. Só
        executa quando unshare cria um namespace de rede e bubblewrap mantém o
        isolamento de usuário, processo, mounts e capacidades.
        """
        arquivo = Path(arquivo_worker).resolve()
        if (not arquivo.is_file() or arquivo.suffix != ".py"
                or self.raiz_projeto not in arquivo.parents):
            raise ErroExtensao("O worker precisa ser um arquivo Python regular dentro do projeto.")
        if sys.prefix == sys.base_prefix:
            raise ErroExtensao("O worker isolado exige o ambiente virtual do J.A.R.V.I.S.")
        if not shutil.which("bwrap"):
            raise ErroExtensao("bubblewrap não está instalado; o worker permanece desativado.")
        if not shutil.which("unshare"):
            raise ErroExtensao("unshare não está disponível; o worker permanece desativado.")
        if not shutil.which("prlimit"):
            raise ErroExtensao("prlimit não está disponível; o worker permanece desativado.")
        declaradas = manifesto.get("ferramentas") if isinstance(manifesto, dict) else None
        if not isinstance(declaradas, list) or not declaradas:
            raise ErroExtensao("Declare ferramentas para o worker isolado.")
        handlers = {}
        for ferramenta in declaradas:
            if not isinstance(ferramenta, dict) or not ferramenta.get("id"):
                raise ErroExtensao("Cada ferramenta do worker precisa de um ID.")
            nome = str(ferramenta["id"])
            handlers[nome] = lambda _nome=nome, **argumentos: self._executar_worker_isolado(
                arquivo, _nome, argumentos
            )
        return self.registrar(manifesto, handlers)

    def _comando_bubblewrap(self, arquivo: Path) -> List[str]:
        """Monta apenas o Python virtual e o worker como leitura; não monta o projeto."""
        raiz_venv = Path(sys.prefix).resolve()
        executavel = Path(os.path.abspath(sys.executable))
        try:
            relativo = executavel.relative_to(raiz_venv)
        except ValueError as exc:
            raise ErroExtensao("O executável Python não pertence ao ambiente virtual.") from exc
        bubblewrap = [
            shutil.which("bwrap") or "bwrap", "--die-with-parent", "--new-session",
            "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
            "--uid", "65534", "--gid", "65534", "--cap-drop", "ALL",
            "--ro-bind", "/usr", "/usr",
        ]
        for caminho in ("/lib", "/lib64"):
            if Path(caminho).exists():
                bubblewrap.extend(["--ro-bind", caminho, caminho])
        bubblewrap.extend([
            "--ro-bind", str(raiz_venv), "/venv",
            "--ro-bind", str(arquivo), "/worker.py",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--clearenv", "--chdir", "/tmp", "--",
            str(Path("/venv") / relativo), "/worker.py",
        ])
        # Criar o namespace de rede externamente evita a tentativa do bubblewrap
        # de alterar o loopback via NETLINK_ROUTE, bloqueada em alguns hosts.
        return [
            shutil.which("unshare") or "unshare", "--user", "--map-root-user",
            "--net", "--fork", "--", *bubblewrap,
        ]

    def _executar_worker_isolado(self, arquivo: Path, ferramenta: str, argumentos: Dict[str, Any]) -> Any:
        try:
            payload = json.dumps({"ferramenta": ferramenta, "argumentos": argumentos}, ensure_ascii=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ErroExtensao("Os argumentos precisam ser serializáveis em JSON.") from exc
        if len(payload) > 65_536:
            raise ErroExtensao("Os argumentos excedem o limite de 64 KB.")
        try:
            prlimit = shutil.which("prlimit")
            if not prlimit:
                raise ErroExtensao("prlimit não está disponível; o worker permanece desativado.")
            comando = [
                prlimit, "--cpu=8", "--as=1073741824", "--nproc=256", "--nofile=64",
                "--fsize=1048576", "--", *self._comando_bubblewrap(arquivo),
            ]
            processo = subprocess.Popen(
                comando, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True, env={},
            )
        except OSError as exc:
            raise ErroExtensao(f"Não consegui iniciar bubblewrap ({type(exc).__name__}).") from exc
        saida = bytearray()
        volume = [0]

        def ler():
            while True:
                bloco = processo.stdout.read(65536)
                if not bloco:
                    return
                volume[0] += len(bloco)
                saida.extend(bloco)
                if volume[0] > 1_000_000:
                    try: os.killpg(processo.pid, signal.SIGKILL)
                    except ProcessLookupError: pass
                    return

        leitor = threading.Thread(target=ler, daemon=True)
        leitor.start()
        try:
            processo.stdin.write(payload)
            processo.stdin.close()
            prazo = time.monotonic() + 10
            while processo.poll() is None and time.monotonic() < prazo:
                time.sleep(0.05)
            if processo.poll() is None:
                raise ErroExtensao("O worker isolado excedeu 10 segundos.")
        except BrokenPipeError as exc:
            raise ErroExtensao("O isolamento bubblewrap foi recusado pelo sistema.") from exc
        finally:
            # Mata também eventuais filhos que tenham herdado stdout e sobrevivido ao worker.
            try: os.killpg(processo.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            if processo.poll() is None:
                processo.wait()
            leitor.join(timeout=1)
            if leitor.is_alive():
                raise ErroExtensao("O worker deixou saída aberta após o encerramento.")
        if volume[0] > 1_000_000:
            raise ErroExtensao("A resposta do worker excedeu 1 MB.")
        if processo.returncode != 0:
            raise ErroExtensao("bubblewrap não conseguiu criar o isolamento exigido; nenhum worker foi habilitado.")
        try:
            return json.loads(saida.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ErroExtensao("O worker não devolveu um resultado JSON válido.") from exc

    def listar(self) -> List[Dict[str, Any]]:
        with self._lock:
            manifestos = [item["manifesto"].copy() for item in self._itens.values()]
        resultado = []
        for manifesto in manifestos:
            ausentes = []
            for depend in manifesto["dependencias"]:
                try:
                    if importlib.util.find_spec(depend) is None:
                        ausentes.append(depend)
                except (ImportError, ModuleNotFoundError, ValueError):
                    ausentes.append(depend)
            testes = [{"caminho": t, "presente": (self.raiz_projeto / t).is_file()} for t in manifesto["testes"]]
            manifesto.update({
                "dependencias_ausentes": ausentes,
                "testes": testes,
                "estado": "disponivel" if not ausentes else "dependencia_ausente",
            })
            resultado.append(manifesto)
        return sorted(resultado, key=lambda item: item["id"])

    def executar(self, extensao_id: str, ferramenta_id: str, argumentos: Optional[Dict[str, Any]] = None,
                 permissoes_concedidas: Iterable[str] = ()) -> Any:
        with self._lock:
            item = self._itens.get(extensao_id)
        if item is None:
            raise KeyError("Extensão não registrada.")
        manifesto = item["manifesto"]
        declaradas = {f["id"] for f in manifesto["ferramentas"]}
        if ferramenta_id not in declaradas:
            raise KeyError("Ferramenta não declarada pela extensão.")
        ausentes = [d for d in manifesto["dependencias"] if importlib.util.find_spec(d) is None]
        if ausentes:
            raise ErroExtensao("Dependências ausentes: " + ", ".join(ausentes))
        faltantes = set(manifesto["permissoes"]) - set(permissoes_concedidas)
        if faltantes:
            auditoria.registrar("extensao_bloqueada", {"id": extensao_id, "permissoes": sorted(faltantes)}, sucesso=False)
            raise PermissionError("Permissões não concedidas: " + ", ".join(sorted(faltantes)))
        return item["handlers"][ferramenta_id](**(argumentos or {}))


def criar_registro_padrao() -> RegistroExtensoes:
    registro = RegistroExtensoes()
    registro.registrar({
        "id": "base_documental", "nome": "Base documental local",
        "finalidade": "Indexar e pesquisar documentos autorizados sem enviá-los à web.",
        "ferramentas": [{"id": "buscar", "descricao": "Busca em documentos indexados"},
                        {"id": "listar", "descricao": "Lista metadados dos documentos"}],
        "permissoes": ["leitura"], "dependencias": ["sqlite3"],
        "configuracoes": {"limite_documento_bytes": 10 * 1024 * 1024},
        "testes": ["tests/test_base_conhecimento.py"],
    }, {
        "buscar": lambda termo="": __import__("core.base_conhecimento", fromlist=["base_conhecimento"]).base_conhecimento.buscar(termo),
        "listar": lambda: __import__("core.base_conhecimento", fromlist=["base_conhecimento"]).base_conhecimento.listar(),
    })
    registro.registrar({
        "id": "automacoes_diagnostico", "nome": "Automações de diagnóstico",
        "finalidade": "Verificações periódicas locais e somente leitura.",
        "ferramentas": [{"id": "listar", "descricao": "Lista rotinas e seus estados"}],
        "permissoes": ["leitura"], "dependencias": ["sqlite3"],
        "configuracoes": {"tipos_permitidos": ["espaco_disco", "servico_jarvis", "ollama_local"]},
        "testes": ["tests/test_automacoes.py"],
    }, {
        "listar": lambda: __import__("core.automacoes", fromlist=["gestor_automacoes"]).gestor_automacoes.listar(),
    })
    registro.registrar({
        "id": "grafo_conhecimento", "nome": "Grafo de conhecimento",
        "finalidade": "Consultar e editar entidades e relações persistidas no SQLite.",
        "ferramentas": [{"id": "obter", "descricao": "Lê entidades e relações reais"}],
        "permissoes": ["leitura"], "dependencias": ["sqlite3"],
        "configuracoes": {"banco_local": True}, "testes": ["tests/test_grafo_conhecimento.py"],
    }, {
        "obter": lambda: __import__("core.grafo", fromlist=["grafo_conhecimento"]).grafo_conhecimento.obter_grafo(),
    })
    registro.registrar({
        "id": "audio", "nome": "Áudio e wake word",
        "finalidade": "Captura, reconhecimento, síntese e detecção da palavra de ativação.",
        "ferramentas": [{"id": "diagnostico", "descricao": "Consulta dependências e dispositivos disponíveis"}],
        "permissoes": ["microfone", "reproducao_audio"],
        "dependencias": ["sounddevice", "faster_whisper"],
        "configuracoes": {"wake_word": "config/voz.yaml"}, "testes": ["tests/test_sessao_voz.py"],
    }, {"diagnostico": _diagnostico_audio})
    return registro


def _diagnostico_audio() -> Dict[str, Any]:
    import importlib.util
    status: Dict[str, Any] = {"sounddevice": importlib.util.find_spec("sounddevice") is not None,
                              "faster_whisper": importlib.util.find_spec("faster_whisper") is not None,
                              "entradas": 0, "saidas": 0}
    if status["sounddevice"]:
        try:
            import sounddevice
            for dispositivo in sounddevice.query_devices():
                status["entradas"] += int(dispositivo.get("max_input_channels", 0) > 0)
                status["saidas"] += int(dispositivo.get("max_output_channels", 0) > 0)
        except Exception as exc:
            status["erro_dispositivo"] = type(exc).__name__
    status["estado"] = "disponivel" if status["entradas"] and status["saidas"] else "sem_dispositivo_completo"
    return status


registro_extensoes = criar_registro_padrao()
