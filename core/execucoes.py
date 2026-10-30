"""Registro local e separado de execuções do chat e resultados operacionais."""
from __future__ import annotations

import sqlite3
import threading
import uuid
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


DB_PATH = Path(__file__).resolve().parent.parent / "data" / "execucoes.db"
_PADROES_SEGREDO = (
    re.compile(r"(?i)\b(?:sk-[A-Za-z0-9_-]{12,}|gsk_[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"(?i)\b(?:api[_-]?key|token|password|senha|secret)\s*[:=]\s*[^\s,;]+"),
    re.compile(r"(?i)\bBearer\s+[^\s,;]+"),
)


def _redigir(texto: str) -> str:
    limpo = str(texto or "")
    for padrao in _PADROES_SEGREDO:
        limpo = padrao.sub("[REDACTED]", limpo)
    return limpo


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class RegistroExecucoes:
    """Mantém relatórios e status verificáveis, sem misturá-los à memória pessoal."""

    def __init__(self, caminho: Optional[Path] = None):
        self.caminho = Path(caminho or DB_PATH)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._lock, self._conexao() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS execucoes (
                    id TEXT PRIMARY KEY,
                    request_id TEXT,
                    tipo TEXT NOT NULL,
                    solicitacao TEXT NOT NULL,
                    resposta TEXT NOT NULL DEFAULT '',
                    estado TEXT NOT NULL,
                    erro TEXT NOT NULL DEFAULT '',
                    iniciada_em TEXT NOT NULL,
                    finalizada_em TEXT NOT NULL DEFAULT '',
                    duracao_ms REAL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_execucoes_data ON execucoes(iniciada_em DESC)")
            conn.commit()
        # Execuções do chat não são jobs retomáveis: após um crash, não reexecutar
        # automaticamente uma solicitação que pode ter efeitos externos.
        self.recuperar_interrompidas()
        try:
            os.chmod(self.caminho, 0o600)
        except OSError:
            pass

    def _conexao(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.caminho), timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def iniciar(self, tipo: str, solicitacao: str, request_id: Optional[str] = None) -> str:
        identificador = uuid.uuid4().hex
        with self._lock, self._conexao() as conn:
            conn.execute(
                "INSERT INTO execucoes(id,request_id,tipo,solicitacao,estado,iniciada_em) VALUES(?,?,?,?,?,?)",
                (identificador, _redigir(str(request_id or ""))[:128], str(tipo)[:40], _redigir(solicitacao)[:12000], "em_andamento", _agora()),
            )
            conn.execute("DELETE FROM execucoes WHERE id NOT IN (SELECT id FROM execucoes ORDER BY iniciada_em DESC LIMIT 5000)")
            conn.commit()
        return identificador

    def finalizar(
        self, identificador: str, estado: str, resposta: str = "", erro: str = "",
        duracao_ms: Optional[float] = None,
    ) -> bool:
        if estado not in {"concluida", "falhou", "cancelada", "interrompida"}:
            raise ValueError("Estado de execução inválido.")
        with self._lock, self._conexao() as conn:
            cursor = conn.execute(
                "UPDATE execucoes SET estado=?,resposta=?,erro=?,finalizada_em=?,duracao_ms=? WHERE id=? AND estado='em_andamento'",
                (estado, _redigir(resposta)[:24000], _redigir(erro)[:1000], _agora(), duracao_ms, identificador),
            )
            conn.commit()
            return cursor.rowcount == 1

    def recuperar_interrompidas(self) -> int:
        """Fecha registros deixados em andamento por encerramento abrupto, sem replay."""
        agora = _agora()
        with self._lock, self._conexao() as conn:
            cursor = conn.execute(
                "UPDATE execucoes SET estado='interrompida', erro='Processo encerrado antes da conclusão; não houve retomada automática.', finalizada_em=? WHERE estado='em_andamento'",
                (agora,),
            )
            conn.commit()
            quantidade = cursor.rowcount
        if quantidade:
            from core.auditoria import auditoria
            auditoria.registrar("execucoes_recuperadas", {"quantidade": quantidade}, sucesso=True)
        return quantidade

    @staticmethod
    def _serializar(row: sqlite3.Row) -> Dict[str, Any]:
        return dict(row)

    def listar(self, limite: int = 50) -> List[Dict[str, Any]]:
        limite = max(1, min(int(limite), 200))
        with self._lock, self._conexao() as conn:
            rows = conn.execute(
                "SELECT id,request_id,tipo,substr(solicitacao,1,200) AS solicitacao,estado,erro,iniciada_em,finalizada_em,duracao_ms FROM execucoes ORDER BY iniciada_em DESC LIMIT ?",
                (limite,),
            ).fetchall()
            return [self._serializar(row) for row in rows]

    def obter(self, identificador: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._conexao() as conn:
            row = conn.execute("SELECT * FROM execucoes WHERE id=?", (identificador,)).fetchone()
            return self._serializar(row) if row else None

    def excluir(self, identificador: str) -> bool:
        with self._lock, self._conexao() as conn:
            cursor = conn.execute("DELETE FROM execucoes WHERE id=?", (identificador,))
            conn.commit()
            return cursor.rowcount == 1

    def relatorio(self, identificador: str) -> Optional[str]:
        item = self.obter(identificador)
        if item is None:
            return None
        return "\n".join((
            "RELATÓRIO DE EXECUÇÃO J.A.R.V.I.S.",
            f"ID: {item['id']}", f"Estado: {item['estado']}", f"Tipo: {item['tipo']}",
            f"Início: {item['iniciada_em']}", f"Fim: {item['finalizada_em'] or 'em andamento'}",
            f"Duração (ms): {item['duracao_ms'] if item['duracao_ms'] is not None else 'não disponível'}",
            "", "Solicitação:", item["solicitacao"], "", "Resultado:", item["resposta"] or "Sem resposta registrada.",
            *( ("", "Erro:", item["erro"]) if item["erro"] else () ),
        ))


registro_execucoes = RegistroExecucoes()
