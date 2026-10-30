"""Agendador local de rotinas de diagnóstico, persistidas e somente leitura."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.auditoria import auditoria
from core.eventos import barramento


DB_PATH = Path(__file__).resolve().parent.parent / "data" / "automacoes.db"
INTERVALO_MINIMO_SEGUNDOS = 60
INTERVALO_MAXIMO_SEGUNDOS = 30 * 24 * 60 * 60


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _iso(valor: datetime) -> str:
    return valor.astimezone(timezone.utc).isoformat(timespec="seconds")


class GestorAutomacoes:
    """Executa apenas verificações internas definidas explicitamente no código."""

    TIPOS = {
        "espaco_disco": "Espaço livre em disco",
        "servico_jarvis": "Estado do serviço J.A.R.V.I.S.",
        "ollama_local": "Estado e modelos do Ollama local",
    }

    def __init__(self, caminho: Optional[Path] = None, intervalo_poll: float = 5.0):
        self.caminho = Path(caminho or DB_PATH)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.intervalo_poll = max(1.0, float(intervalo_poll))
        self._lock = threading.RLock()
        self._parar = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._em_execucao: set[int] = set()
        with self._lock, self._conexao() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS automacoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    tipo TEXT NOT NULL,
                    intervalo_segundos INTEGER NOT NULL,
                    habilitada INTEGER NOT NULL DEFAULT 1,
                    proxima_execucao TEXT NOT NULL,
                    criada_em TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS execucoes_automacao (
                    id TEXT PRIMARY KEY,
                    automacao_id INTEGER NOT NULL REFERENCES automacoes(id) ON DELETE CASCADE,
                    estado TEXT NOT NULL,
                    resultado TEXT NOT NULL DEFAULT '',
                    erro TEXT NOT NULL DEFAULT '',
                    iniciada_em TEXT NOT NULL,
                    finalizada_em TEXT NOT NULL DEFAULT '',
                    duracao_ms REAL
                );
                CREATE INDEX IF NOT EXISTS idx_automacoes_vencidas ON automacoes(habilitada, proxima_execucao);
                CREATE INDEX IF NOT EXISTS idx_execucoes_automacao_data ON execucoes_automacao(automacao_id, iniciada_em DESC);
            """)
            conn.commit()
        try:
            os.chmod(self.caminho, 0o600)
        except OSError:
            pass

    def _conexao(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.caminho), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def criar(self, nome: str, tipo: str, intervalo_segundos: int, habilitada: bool = True) -> Dict[str, Any]:
        nome = str(nome or "").strip()[:100]
        if not nome:
            raise ValueError("Informe um nome para a automação.")
        if tipo not in self.TIPOS:
            raise ValueError("Tipo de automação não permitido.")
        try:
            intervalo = int(intervalo_segundos)
        except (TypeError, ValueError):
            raise ValueError("Intervalo deve ser um número inteiro de segundos.")
        if not INTERVALO_MINIMO_SEGUNDOS <= intervalo <= INTERVALO_MAXIMO_SEGUNDOS:
            raise ValueError("O intervalo deve estar entre 1 minuto e 30 dias.")
        agora = _agora()
        proxima = _iso(agora + timedelta(seconds=intervalo))
        with self._lock, self._conexao() as conn:
            cursor = conn.execute(
                "INSERT INTO automacoes(nome,tipo,intervalo_segundos,habilitada,proxima_execucao,criada_em) VALUES(?,?,?,?,?,?)",
                (nome, tipo, intervalo, int(bool(habilitada)), proxima, _iso(agora)),
            )
            conn.commit()
            identificador = int(cursor.lastrowid)
        auditoria.registrar("automacao_criada", {"id": identificador, "tipo": tipo, "intervalo_segundos": intervalo})
        return self.obter(identificador) or {}

    def obter(self, identificador: int) -> Optional[Dict[str, Any]]:
        with self._lock, self._conexao() as conn:
            row = conn.execute("""
                SELECT a.*,
                    (SELECT estado FROM execucoes_automacao e WHERE e.automacao_id=a.id ORDER BY e.iniciada_em DESC LIMIT 1) AS ultima_execucao_estado,
                    (SELECT iniciada_em FROM execucoes_automacao e WHERE e.automacao_id=a.id ORDER BY e.iniciada_em DESC LIMIT 1) AS ultima_execucao_em,
                    (SELECT resultado FROM execucoes_automacao e WHERE e.automacao_id=a.id ORDER BY e.iniciada_em DESC LIMIT 1) AS ultimo_resultado
                FROM automacoes a WHERE a.id=?
            """, (int(identificador),)).fetchone()
            if row is None:
                return None
            item = dict(row)
            item["habilitada"] = bool(item["habilitada"])
            item["tipo_descricao"] = self.TIPOS.get(item["tipo"], item["tipo"])
            return item

    def listar(self) -> List[Dict[str, Any]]:
        with self._lock, self._conexao() as conn:
            ids = [int(row[0]) for row in conn.execute("SELECT id FROM automacoes ORDER BY id DESC")]
        return [item for identificador in ids if (item := self.obter(identificador)) is not None]

    def editar(self, identificador: int, *, nome: Optional[str] = None, habilitada: Optional[bool] = None,
               intervalo_segundos: Optional[int] = None) -> Optional[Dict[str, Any]]:
        atual = self.obter(identificador)
        if atual is None:
            return None
        novo_nome = str(nome if nome is not None else atual["nome"]).strip()[:100]
        if not novo_nome:
            raise ValueError("Informe um nome para a automação.")
        intervalo = int(intervalo_segundos if intervalo_segundos is not None else atual["intervalo_segundos"])
        if not INTERVALO_MINIMO_SEGUNDOS <= intervalo <= INTERVALO_MAXIMO_SEGUNDOS:
            raise ValueError("O intervalo deve estar entre 1 minuto e 30 dias.")
        ativo = atual["habilitada"] if habilitada is None else bool(habilitada)
        proxima = _iso(_agora() + timedelta(seconds=intervalo))
        with self._lock, self._conexao() as conn:
            conn.execute("UPDATE automacoes SET nome=?,habilitada=?,intervalo_segundos=?,proxima_execucao=? WHERE id=?",
                         (novo_nome, int(ativo), intervalo, proxima, int(identificador)))
            conn.commit()
        return self.obter(identificador)

    def excluir(self, identificador: int) -> bool:
        with self._lock, self._conexao() as conn:
            cursor = conn.execute("DELETE FROM automacoes WHERE id=?", (int(identificador),))
            conn.commit()
            removido = cursor.rowcount == 1
        if removido:
            auditoria.registrar("automacao_excluida", {"id": int(identificador)})
        return removido

    def _executar_verificacao(self, tipo: str) -> str:
        if tipo == "espaco_disco":
            uso = shutil.disk_usage(Path.home())
            livre_pct = round(100 * uso.free / uso.total, 1) if uso.total else 0.0
            return json.dumps({"caminho": str(Path.home()), "total_bytes": uso.total,
                               "usado_bytes": uso.used, "livre_bytes": uso.free,
                               "livre_percentual": livre_pct}, ensure_ascii=False)
        if tipo == "servico_jarvis":
            if shutil.which("systemctl") is None:
                raise RuntimeError("systemctl não está disponível neste sistema.")
            processo = subprocess.run(["systemctl", "--user", "is-active", "jarvis.service"],
                                      capture_output=True, text=True, timeout=4, check=False)
            estado = (processo.stdout or processo.stderr).strip() or "sem estado informado"
            return json.dumps({"servico": "jarvis.service", "estado": estado,
                               "codigo_saida": processo.returncode}, ensure_ascii=False)
        if tipo == "ollama_local":
            req = urllib.request.Request("http://127.0.0.1:11434/api/tags", headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=3) as resposta:
                dados = json.loads(resposta.read(1_000_000).decode("utf-8"))
            modelos = [str(m.get("name", "")) for m in dados.get("models", []) if m.get("name")]
            return json.dumps({"conectado": True, "modelos": modelos}, ensure_ascii=False)
        raise ValueError("Tipo de verificação não permitido.")

    def executar(self, identificador: int, *, agendada: bool = False) -> Dict[str, Any]:
        item = self.obter(identificador)
        if item is None:
            raise KeyError("Automação não encontrada.")
        with self._lock:
            if identificador in self._em_execucao:
                raise RuntimeError("Esta automação já está executando.")
            self._em_execucao.add(identificador)
            if agendada:
                proxima = _iso(_agora() + timedelta(seconds=item["intervalo_segundos"]))
                with self._conexao() as conn:
                    conn.execute("UPDATE automacoes SET proxima_execucao=? WHERE id=?", (proxima, identificador))
                    conn.commit()
        inicio = time.perf_counter()
        iniciada = _iso(_agora())
        execucao_id = uuid.uuid4().hex
        estado, resultado, erro = "concluida", "", ""
        try:
            resultado = self._executar_verificacao(item["tipo"])
        except Exception as exc:
            estado = "falhou"
            erro = f"{type(exc).__name__}: verificação não concluída."
        duracao = round((time.perf_counter() - inicio) * 1000, 2)
        finalizada = _iso(_agora())
        try:
            with self._lock, self._conexao() as conn:
                conn.execute("""INSERT INTO execucoes_automacao
                    (id,automacao_id,estado,resultado,erro,iniciada_em,finalizada_em,duracao_ms)
                    VALUES(?,?,?,?,?,?,?,?)""",
                    (execucao_id, identificador, estado, resultado[:4000], erro, iniciada, finalizada, duracao))
                conn.commit()
        finally:
            with self._lock:
                self._em_execucao.discard(identificador)
        saida = {"id": execucao_id, "automacao_id": identificador, "nome": item["nome"],
                 "tipo": item["tipo"], "estado": estado, "resultado": resultado,
                 "erro": erro, "iniciada_em": iniciada, "finalizada_em": finalizada, "duracao_ms": duracao}
        auditoria.registrar("automacao_executada", {"id": identificador, "tipo": item["tipo"], "estado": estado}, sucesso=estado == "concluida")
        barramento.publicar("automacao_execucao", saida)
        return saida

    def historico(self, identificador: int, limite: int = 30) -> List[Dict[str, Any]]:
        limite = max(1, min(int(limite), 100))
        with self._lock, self._conexao() as conn:
            rows = conn.execute("SELECT * FROM execucoes_automacao WHERE automacao_id=? ORDER BY iniciada_em DESC LIMIT ?",
                                (int(identificador), limite)).fetchall()
            return [dict(row) for row in rows]

    def iniciar_agendador(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._parar.clear()
            self._thread = threading.Thread(target=self._loop_agendador, name="jarvis-automacoes", daemon=True)
            self._thread.start()

    def parar_agendador(self) -> None:
        self._parar.set()
        thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=max(1.0, self.intervalo_poll + 0.5))

    def _loop_agendador(self) -> None:
        while not self._parar.wait(self.intervalo_poll):
            agora = _iso(_agora())
            with self._lock, self._conexao() as conn:
                ids = [int(r[0]) for r in conn.execute(
                    "SELECT id FROM automacoes WHERE habilitada=1 AND proxima_execucao<=? ORDER BY proxima_execucao", (agora,)
                )]
            for identificador in ids:
                try:
                    self.executar(identificador, agendada=True)
                except Exception:
                    # Uma automação individual não pode encerrar o agendador.
                    continue


gestor_automacoes = GestorAutomacoes()
