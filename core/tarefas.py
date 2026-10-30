"""Fluxos persistentes e limitados para verificações de engenharia autorizadas.

Este executor aceita somente um arquivo tests/test_*.py e duas etapas fixas:
pytest e validação do diff. Ele não interpreta comandos nem salva conteúdo de chat.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.auditoria import auditoria
from core.eventos import barramento


RAIZ = Path(__file__).resolve().parent.parent
DB_PATH = RAIZ / "data" / "tarefas.db"
_ARQUIVO_TESTE = re.compile(r"^test_[A-Za-z0-9_]+\.py$")
_ETAPAS_PROJETO = (
    ("pytest_suite", "Executar suíte completa de testes"),
    ("compileall", "Compilar módulos Python"),
    ("node_app", "Validar sintaxe da HUD principal"),
    ("node_orbe", "Validar sintaxe da orbe"),
    ("verificar_diff", "Verificar diff e estado Git"),
)


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class GerenciadorTarefas:
    """Executa tarefas verificáveis com checkpoints, confirmação e recuperação explícitos."""

    def __init__(self, caminho: Optional[Path] = None, raiz: Path = RAIZ):
        self.raiz = Path(raiz).resolve()
        self.caminho = Path(caminho or DB_PATH)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cancelamentos: Dict[str, threading.Event] = {}
        self._processos: Dict[str, subprocess.Popen] = {}
        with self._conexao() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS tarefas (
                    id TEXT PRIMARY KEY, tipo TEXT NOT NULL, arquivo TEXT NOT NULL,
                    sha256 TEXT NOT NULL, estado TEXT NOT NULL, etapa_atual INTEGER NOT NULL DEFAULT 0,
                    solicitante TEXT NOT NULL, criada_em TEXT NOT NULL, atualizada_em TEXT NOT NULL,
                    erro TEXT NOT NULL DEFAULT '', resultado_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS etapas_tarefa (
                    tarefa_id TEXT NOT NULL REFERENCES tarefas(id) ON DELETE CASCADE,
                    numero INTEGER NOT NULL, acao TEXT NOT NULL, estado TEXT NOT NULL,
                    iniciada_em TEXT NOT NULL DEFAULT '', finalizada_em TEXT NOT NULL DEFAULT '',
                    codigo_saida INTEGER, resumo TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(tarefa_id, numero)
                );
                CREATE INDEX IF NOT EXISTS idx_tarefas_atualizadas ON tarefas(atualizada_em DESC);
            """)
            conn.commit()
        try:
            os.chmod(self.caminho, 0o600)
        except OSError:
            pass
        self.recuperar_interrompidas()

    def _conexao(self):
        conn = sqlite3.connect(str(self.caminho), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _resolver_teste(self, arquivo: str) -> Path:
        if not isinstance(arquivo, str) or not _ARQUIVO_TESTE.fullmatch(Path(arquivo).name) or Path(arquivo).name != arquivo:
            raise ValueError("A tarefa aceita somente um arquivo tests/test_*.py.")
        destino = (self.raiz / "tests" / arquivo).resolve()
        if destino.parent != (self.raiz / "tests").resolve() or not destino.is_file():
            raise ValueError("O arquivo de teste não existe em tests/.")
        rastreado = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", f"tests/{arquivo}"],
            cwd=self.raiz, capture_output=True, timeout=10, check=False,
        )
        if rastreado.returncode != 0:
            raise ValueError("O arquivo de teste precisa estar versionado para entrar na tarefa.")
        return destino

    def criar_tarefa_testes(self, arquivo: str, solicitante: str = "") -> Dict[str, Any]:
        destino = self._resolver_teste(arquivo)
        digest = hashlib.sha256(destino.read_bytes()).hexdigest()
        identificador, agora = uuid.uuid4().hex, _agora()
        with self._conexao() as conn:
            conn.execute(
                "INSERT INTO tarefas(id,tipo,arquivo,sha256,estado,solicitante,criada_em,atualizada_em) VALUES(?,?,?,?,?,?,?,?)",
                (identificador, "pytest_verificado", arquivo, digest, "aguardando_confirmacao", str(solicitante)[:80], agora, agora),
            )
            conn.executemany(
                "INSERT INTO etapas_tarefa(tarefa_id,numero,acao,estado) VALUES(?,?,?,?)",
                [(identificador, 0, "pytest", "pendente"), (identificador, 1, "verificar_diff", "pendente")],
            )
            conn.commit()
        auditoria.registrar("tarefa_verificada_criada", {"id": identificador, "tipo": "pytest_verificado", "arquivo": arquivo})
        self._publicar(identificador)
        return self.obter(identificador)

    def criar_validacao_projeto(self, solicitante: str = "") -> Dict[str, Any]:
        """Cria uma verificação multi-etapas sem aceitar comandos ou planos livres."""
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.raiz, capture_output=True,
            text=True, timeout=10, check=False,
        )
        if head.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40,64}", head.stdout.strip()):
            raise ValueError("Não consegui identificar a revisão Git desta validação.")
        identificador, agora = uuid.uuid4().hex, _agora()
        with self._conexao() as conn:
            conn.execute(
                "INSERT INTO tarefas(id,tipo,arquivo,sha256,estado,solicitante,criada_em,atualizada_em) VALUES(?,?,?,?,?,?,?,?)",
                (identificador, "validacao_projeto", "projeto", head.stdout.strip(), "aguardando_confirmacao", str(solicitante)[:80], agora, agora),
            )
            conn.executemany(
                "INSERT INTO etapas_tarefa(tarefa_id,numero,acao,estado) VALUES(?,?,?,?)",
                [(identificador, i, acao, "pendente") for i, (acao, _descricao) in enumerate(_ETAPAS_PROJETO)],
            )
            conn.commit()
        auditoria.registrar("tarefa_verificada_criada", {"id": identificador, "tipo": "validacao_projeto"})
        self._publicar(identificador)
        return self.obter(identificador)

    def obter(self, identificador: str) -> Optional[Dict[str, Any]]:
        with self._conexao() as conn:
            row = conn.execute("SELECT * FROM tarefas WHERE id=?", (identificador,)).fetchone()
            if row is None:
                return None
            tarefa = dict(row)
            tarefa["resultado"] = json.loads(tarefa.pop("resultado_json") or "{}")
            tarefa["etapas"] = [dict(e) for e in conn.execute(
                "SELECT numero,acao,estado,iniciada_em,finalizada_em,codigo_saida,resumo FROM etapas_tarefa WHERE tarefa_id=? ORDER BY numero",
                (identificador,),
            )]
            return tarefa

    def listar(self, limite: int = 50) -> List[Dict[str, Any]]:
        limite = max(1, min(int(limite), 100))
        with self._conexao() as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM tarefas ORDER BY atualizada_em DESC LIMIT ?", (limite,))]
        return [self.obter(i) for i in ids]

    def recuperar_interrompidas(self) -> int:
        agora = _agora()
        with self._conexao() as conn:
            rows = conn.execute("SELECT id,etapa_atual,estado FROM tarefas WHERE estado IN ('em_execucao','aguardando_confirmacao')").fetchall()
            for row in rows:
                conn.execute("UPDATE tarefas SET estado='interrompida',erro='Processo reiniciado; requer retomada explícita.',atualizada_em=? WHERE id=?", (agora, row["id"]))
                if row["estado"] == "em_execucao":
                    conn.execute("UPDATE etapas_tarefa SET estado='interrompida',finalizada_em=?,resumo='Execução interrompida; requer retomada explícita.' WHERE tarefa_id=? AND numero=? AND estado='em_execucao'", (agora, row["id"], row["etapa_atual"]))
            conn.commit()
        for row in rows:
            auditoria.registrar("tarefa_verificada_interrompida", {"id": row["id"], "etapa": row["etapa_atual"]}, sucesso=False)
        return len(rows)

    def publicar(self, identificador: str) -> None:
        """Sincroniza o estado persistido com o snapshot e clientes WebSocket."""
        self._publicar(identificador)

    def confirmar(self, identificador: str, *, retomar: bool = False) -> Dict[str, Any]:
        with self._lock:
            tarefa = self.obter(identificador)
            estados = {"aguardando_confirmacao"} if not retomar else {"pausada", "interrompida"}
            if tarefa is None or tarefa["estado"] not in estados:
                raise ValueError("A tarefa não está aguardando esta confirmação.")
            if tarefa["tipo"] == "validacao_projeto":
                destino = self.raiz
                head = subprocess.run(
                    ["git", "rev-parse", "HEAD"], cwd=self.raiz, capture_output=True,
                    text=True, timeout=10, check=False,
                )
                digest = head.stdout.strip() if head.returncode == 0 else ""
            else:
                destino = self._resolver_teste(tarefa["arquivo"])
                digest = hashlib.sha256(destino.read_bytes()).hexdigest()
            if digest != tarefa["sha256"]:
                self._atualizar(identificador, estado="falhou", erro="O arquivo autorizado ou a revisão Git mudou desde a confirmação anterior.")
                raise ValueError("O arquivo autorizado ou a revisão Git mudou; crie uma nova tarefa após revisá-los.")
            self._verificar_ambiente_limpo()
            cancelamento = threading.Event()
            self._cancelamentos[identificador] = cancelamento
            self._atualizar(identificador, estado="em_execucao", erro="")
        try:
            try:
                return self._executar(identificador, destino, cancelamento)
            except Exception as exc:
                tarefa = self.obter(identificador)
                numero = min(int(tarefa["etapa_atual"]), len(tarefa["etapas"]) - 1)
                with self._conexao() as conn:
                    conn.execute(
                        "UPDATE etapas_tarefa SET estado='falhou',finalizada_em=?,resumo=? WHERE tarefa_id=? AND numero=? AND estado='em_execucao'",
                        (_agora(), f"Falha interna: {type(exc).__name__}.", identificador, numero),
                    )
                    conn.commit()
                self._atualizar(identificador, estado="falhou", erro=f"Falha interna: {type(exc).__name__}.")
                auditoria.registrar("tarefa_verificada_finalizada", {"id": identificador, "estado": "falhou", "erro": type(exc).__name__}, sucesso=False)
                return self.obter(identificador)
        finally:
            with self._lock:
                self._cancelamentos.pop(identificador, None)
                self._processos.pop(identificador, None)

    def _verificar_ambiente_limpo(self) -> None:
        diff = subprocess.run(["git", "diff", "--quiet", "--", ".", ":!config/interface.yaml"], cwd=self.raiz, timeout=10, check=False)
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=self.raiz, capture_output=True, text=True, timeout=10, check=False)
        outros = [l for l in status.stdout.splitlines() if len(l) > 3 and l[3:].split(" -> ")[-1] != "config/interface.yaml"]
        if diff.returncode != 0 or status.returncode != 0 or outros:
            raise ValueError("Há alterações locais além de config/interface.yaml; revise-as antes de executar testes.")

    def _atualizar(self, identificador: str, **campos: Any) -> None:
        permitidos = {"estado", "etapa_atual", "erro", "resultado_json"}
        if set(campos) - permitidos:
            raise ValueError("Campo de tarefa inválido.")
        campos["atualizada_em"] = _agora()
        sql = ",".join(f"{nome}=?" for nome in campos)
        with self._conexao() as conn:
            conn.execute(f"UPDATE tarefas SET {sql} WHERE id=?", (*campos.values(), identificador))
            conn.commit()
        self._publicar(identificador)

    def _executar(self, identificador: str, destino: Path, cancelamento: threading.Event) -> Dict[str, Any]:
        tarefa = self.obter(identificador)
        saidas: Dict[str, Any] = dict(tarefa["resultado"])
        total_etapas = len(tarefa["etapas"])
        for numero in range(int(tarefa["etapa_atual"]), total_etapas):
            if cancelamento.is_set():
                self._atualizar(identificador, estado="cancelada")
                break
            tarefa = self.obter(identificador)
            if tarefa["estado"] == "pausa_solicitada":
                self._atualizar(identificador, estado="pausada")
                break
            acao = tarefa["etapas"][numero]["acao"]
            agora = _agora()
            with self._conexao() as conn:
                conn.execute("UPDATE tarefas SET etapa_atual=?,atualizada_em=? WHERE id=?", (numero, agora, identificador))
                conn.execute("UPDATE etapas_tarefa SET estado='em_execucao',iniciada_em=?,finalizada_em='',codigo_saida=NULL,resumo='' WHERE tarefa_id=? AND numero=?", (agora, identificador, numero))
                conn.commit()
            self._publicar(identificador)
            comandos = {
                "pytest_suite": ([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], 300),
                "compileall": ([sys.executable, "-m", "compileall", "-q", "core", "ferramentas", "interface", "tests"], 60),
                "node_app": ([shutil.which("node") or "node", "--check", "interface/web/app.js"], 30),
                "node_orbe": ([shutil.which("node") or "node", "--check", "interface/web/orbe.js"], 30),
            }
            if acao in {"pytest", "pytest_suite"}:
                comando, timeout = comandos.get(acao, ([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(destino.relative_to(self.raiz))], 180))
                resultado = self._rodar(comando, identificador, cancelamento, timeout=timeout)
                texto = resultado["texto"]
                aprovado = self._contar(texto, r"(\d+) passed")
                falho = self._contar(texto, r"(\d+) failed")
                ignorado = self._contar(texto, r"(\d+) (?:skipped|deselected|xfailed)")
                resumo = f"código {resultado['codigo']}; {aprovado} aprovados, {falho} falhos, {ignorado} sem execução"
                saidas.update({"aprovados": aprovado, "falhos": falho, "sem_execucao": ignorado})
                codigo = resultado["codigo"]
            else:
                comando, timeout = comandos.get(acao, (["git", "diff", "--check"], 30))
                resultado = self._rodar(comando, identificador, cancelamento, timeout=timeout)
                codigo = resultado["codigo"]
                if acao == "verificar_diff":
                    status = subprocess.run(
                        ["git", "status", "--porcelain", "--untracked-files=all"], cwd=self.raiz,
                        capture_output=True, text=True, timeout=10, check=False,
                    )
                    inesperados = [linha for linha in status.stdout.splitlines()
                                   if len(linha) > 3 and linha[3:].split(" -> ")[-1] != "config/interface.yaml"]
                    codigo = codigo if status.returncode == 0 and not inesperados else 1
                    resumo = "diff limpo" if codigo == 0 else "diff ou estado Git inesperado"
                    saidas["diff_limpo"] = codigo == 0
                else:
                    resumo = "verificação aprovada" if codigo == 0 else "verificação falhou"
                    saidas[acao] = codigo == 0
            agora = _agora()
            status_etapa = "concluida" if codigo == 0 and not cancelamento.is_set() else "cancelada" if cancelamento.is_set() else "falhou"
            with self._conexao() as conn:
                conn.execute("UPDATE etapas_tarefa SET estado=?,finalizada_em=?,codigo_saida=?,resumo=? WHERE tarefa_id=? AND numero=?", (status_etapa, agora, codigo, resumo, identificador, numero))
                conn.commit()
            if status_etapa != "concluida":
                self._atualizar(identificador, estado="cancelada" if status_etapa == "cancelada" else "falhou", resultado_json=json.dumps(saidas))
                break
            self._atualizar(identificador, etapa_atual=numero + 1, resultado_json=json.dumps(saidas))
        tarefa = self.obter(identificador)
        if tarefa["estado"] in {"em_execucao", "pausa_solicitada"} and tarefa["etapa_atual"] >= total_etapas:
            self._atualizar(identificador, estado="concluida", resultado_json=json.dumps(saidas))
        final = self.obter(identificador)
        auditoria.registrar("tarefa_verificada_finalizada", {"id": identificador, "estado": final["estado"], "etapas": len(final["etapas"])}, sucesso=final["estado"] == "concluida")
        return final

    @staticmethod
    def _contar(texto: str, padrao: str) -> int:
        encontrados = re.findall(padrao, texto)
        return int(encontrados[-1]) if encontrados else 0

    def _rodar(self, comando: List[str], identificador: str, cancelamento: threading.Event, timeout: int) -> Dict[str, Any]:
        """Roda o teste sem herdar credenciais nem o HOME/cache do usuário."""
        with tempfile.TemporaryDirectory(prefix="jarvis-testes-") as home_temporario:
            ambiente = {
                "PATH": "/usr/bin:/bin", "HOME": home_temporario, "TMPDIR": home_temporario,
                "XDG_CACHE_HOME": str(Path(home_temporario) / ".cache"),
                "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
                "JARVIS_ENGINEERING_TEST": "1",
                "LANG": os.environ.get("LANG", "C.UTF-8"),
                "LC_ALL": os.environ.get("LC_ALL", os.environ.get("LANG", "C.UTF-8")),
            }
            processo = subprocess.Popen(
                comando, cwd=self.raiz, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, start_new_session=True, env=ambiente,
            )
            return self._acompanhar_processo(processo, identificador, cancelamento, timeout)

    def _acompanhar_processo(
        self, processo: subprocess.Popen, identificador: str,
        cancelamento: threading.Event, timeout: int,
    ) -> Dict[str, Any]:
        with self._lock:
            self._processos[identificador] = processo
        saida = bytearray()
        total = [0]

        def ler_saida():
            while True:
                bloco = processo.stdout.read(65536)
                if not bloco:
                    return
                total[0] += len(bloco)
                saida.extend(bloco)
                if len(saida) > 1_000_000:
                    del saida[:-1_000_000]
                if total[0] > 8_000_000:
                    try: os.killpg(processo.pid, signal.SIGKILL)
                    except ProcessLookupError: pass
                    return

        leitor = threading.Thread(target=ler_saida, daemon=True)
        leitor.start()
        inicio = time.monotonic()
        while processo.poll() is None:
            if cancelamento.wait(0.1):
                try:
                    os.killpg(processo.pid, signal.SIGTERM)
                    processo.wait(timeout=1)
                except (ProcessLookupError, subprocess.TimeoutExpired):
                    try: os.killpg(processo.pid, signal.SIGKILL)
                    except ProcessLookupError: pass
                break
            if time.monotonic() - inicio > timeout:
                try: os.killpg(processo.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                processo.wait()
                break
        leitor.join(timeout=2)
        codigo = processo.returncode if processo.returncode is not None else -1
        texto = saida.decode("utf-8", errors="replace")
        if total[0] > 8_000_000:
            texto += "\nOUTPUT_LIMIT"
        if time.monotonic() - inicio > timeout:
            texto += "\nTIMEOUT"
        return {"codigo": codigo, "texto": texto}

    def pausar(self, identificador: str) -> Dict[str, Any]:
        tarefa = self.obter(identificador)
        if tarefa is None or tarefa["estado"] != "em_execucao":
            raise ValueError("Apenas uma tarefa em execução pode ser pausada.")
        self._atualizar(identificador, estado="pausa_solicitada")
        return self.obter(identificador)

    def cancelar(self, identificador: str) -> Dict[str, Any]:
        tarefa = self.obter(identificador)
        if tarefa is None or tarefa["estado"] in {"concluida", "falhou", "cancelada"}:
            raise ValueError("A tarefa não pode mais ser cancelada.")
        with self._lock:
            evento = self._cancelamentos.get(identificador)
            processo = self._processos.get(identificador)
            if evento:
                evento.set()
            else:
                self._atualizar(identificador, estado="cancelada")
            if processo is not None and processo.poll() is None:
                try: os.killpg(processo.pid, signal.SIGTERM)
                except ProcessLookupError: pass
        auditoria.registrar("tarefa_verificada_cancelamento_solicitado", {"id": identificador}, sucesso=True)
        return self.obter(identificador)

    def _publicar(self, identificador: str) -> None:
        tarefa = self.obter(identificador)
        if not tarefa:
            return
        etapas = tarefa["etapas"]
        atual = tarefa["etapa_atual"]
        descricoes = dict(_ETAPAS_PROJETO)
        descricoes.update({"pytest": "Executar pytest do arquivo autorizado", "verificar_diff": "Verificar diff sem alterações locais inesperadas"})
        statuses = [{"descricao": descricoes.get(e["acao"], "Verificação allowlisted"), "status": e["estado"]} for e in etapas]
        progresso = 100 if tarefa["estado"] == "concluida" else int(100 * atual / max(1, len(etapas)))
        try:
            decorrido = max(0, int((datetime.now(timezone.utc) - datetime.fromisoformat(tarefa["criada_em"])).total_seconds()))
        except (TypeError, ValueError):
            decorrido = 0
        barramento.publicar("tarefa", {
            "id": identificador, "nome": ("Validação do projeto" if tarefa["tipo"] == "validacao_projeto" else f"Testes controlados: {tarefa['arquivo']}"), "status": tarefa["estado"],
            "etapa_atual": min(atual, len(etapas)), "total_etapas": len(etapas), "progresso": progresso,
            "tempo_estimado": "pytest até 300s; verificações até 60s", "tempo_decorrido": f"{decorrido}s",
            "status_etapas": statuses,
        })


def _caminho_db_padrao() -> Path:
    """Isola tarefas auxiliares iniciadas pela suíte para não tocar no banco vivo."""
    if os.environ.get("JARVIS_ENGINEERING_TEST") == "1":
        return Path(os.environ.get("TMPDIR") or tempfile.gettempdir()) / "tarefas-engineering-tests.db"
    return DB_PATH


tarefas_verificadas = GerenciadorTarefas(caminho=_caminho_db_padrao())
