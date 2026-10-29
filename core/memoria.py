"""
core/memoria.py - Sistema de Memória Persistente do J.A.R.V.I.S.
Gerencia armazenamento local em SQLite para informações que o usuário
solicita explicitamente que o assistente memorize.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJETO_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJETO_DIR / "data" / "jarvis_memoria.db"


class GerenciadorMemoria:
    """Gerencia leitura, escrita, busca e exclusão de memórias persistentes."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._inicializar_banco()

    def _obter_conexao(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _inicializar_banco(self) -> None:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS memorias (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chave TEXT NOT NULL,
                    categoria TEXT DEFAULT 'geral',
                    conteudo TEXT NOT NULL,
                    tags TEXT DEFAULT '',
                    criado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_memorias_chave ON memorias(chave)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_memorias_categoria ON memorias(categoria)"
            )
            conn.commit()

    def salvar(
        self,
        conteudo: str,
        chave: Optional[str] = None,
        categoria: str = "geral",
        tags: str = "",
    ) -> Dict[str, Any]:
        """Salva uma nova informação ou atualiza existente por chave."""
        conteudo = conteudo.strip()
        if not conteudo:
            raise ValueError("Conteúdo da memória não pode ser vazio.")

        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        if not chave:
            palavras = [p for p in conteudo.split() if len(p) > 3]
            chave = "_".join(palavras[:3]).lower() if palavras else f"mem_{int(datetime.now().timestamp())}"
        chave = chave.strip().lower()

        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM memorias WHERE chave = ?", (chave,))
            existente = cursor.fetchone()

            if existente:
                cursor.execute(
                    """
                    UPDATE memorias
                    SET conteudo = ?, categoria = ?, tags = ?, atualizado_em = ?
                    WHERE id = ?
                    """,
                    (conteudo, categoria, tags, agora, existente["id"]),
                )
                memoria_id = existente["id"]
            else:
                cursor.execute(
                    """
                    INSERT INTO memorias (chave, categoria, conteudo, tags, criado_em, atualizado_em)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (chave, categoria, conteudo, tags, agora, agora),
                )
                memoria_id = cursor.lastrowid

            conn.commit()

            # Notifica e sincroniza com o Grafo de Conhecimento
            try:
                from core.grafo import grafo_conhecimento
                grafo_conhecimento.sincronizar_memoria(memoria_id, chave, categoria, conteudo)
            except Exception:
                pass

            return {
                "id": memoria_id,
                "chave": chave,
                "categoria": categoria,
                "conteudo": conteudo,
                "tags": tags,
                "criado_em": agora,
                "atualizado_em": agora,
                "confirmado": True,
            }

    def obter_por_id(self, memoria_id: int) -> Optional[Dict[str, Any]]:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM memorias WHERE id = ?", (memoria_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def obter_por_chave(self, chave: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM memorias WHERE chave = ?", (chave.lower().strip(),))
            row = cursor.fetchone()
            return dict(row) if row else None

    def listar(
        self,
        categoria: Optional[str] = None,
        busca: Optional[str] = None,
        limite: int = 100,
    ) -> List[Dict[str, Any]]:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            query = "SELECT * FROM memorias WHERE 1=1"
            params: List[Any] = []

            if categoria and categoria != "todas":
                query += " AND categoria = ?"
                params.append(categoria)

            if busca:
                query += " AND (chave LIKE ? OR conteudo LIKE ? OR tags LIKE ?)"
                termo = f"%{busca}%"
                params.extend([termo, termo, termo])

            query += " ORDER BY id DESC LIMIT ?"
            params.append(limite)

            cursor.execute(query, params)
            return [dict(row) for row in cursor.fetchall()]

    def atualizar(
        self,
        memoria_id: int,
        conteudo: str,
        chave: Optional[str] = None,
        categoria: Optional[str] = None,
        tags: Optional[str] = None,
    ) -> bool:
        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM memorias WHERE id = ?", (memoria_id,))
            existente = cursor.fetchone()
            if not existente:
                return False

            nova_chave = (chave or existente["chave"]).strip().lower()
            nova_cat = categoria or existente["categoria"]
            novas_tags = tags if tags is not None else existente["tags"]

            cursor.execute(
                """
                UPDATE memorias
                SET chave = ?, categoria = ?, conteudo = ?, tags = ?, atualizado_em = ?
                WHERE id = ?
                """,
                (nova_chave, nova_cat, conteudo.strip(), novas_tags, agora, memoria_id),
            )
            conn.commit()

            try:
                from core.grafo import grafo_conhecimento
                grafo_conhecimento.sincronizar_memoria(memoria_id, nova_chave, nova_cat, conteudo.strip())
            except Exception:
                pass

            return True

    def excluir(self, chave_ou_id: Any) -> bool:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            if isinstance(chave_ou_id, int) or (isinstance(chave_ou_id, str) and chave_ou_id.isdigit()):
                cursor.execute("DELETE FROM memorias WHERE id = ?", (int(chave_ou_id),))
            else:
                cursor.execute("DELETE FROM memorias WHERE chave = ?", (str(chave_ou_id).lower().strip(),))
            removido = cursor.rowcount > 0
            conn.commit()

            if removido:
                try:
                    from core.grafo import grafo_conhecimento
                    grafo_conhecimento.remover_no(f"mem_{chave_ou_id}")
                except Exception:
                    pass

            return removido

    def buscar_relevantes(self, texto: str, limite: int = 3) -> List[Dict[str, Any]]:
        """Recupera memórias semanticamente relevantes para uma consulta."""
        import re
        palavras = [p.lower() for p in re.findall(r"\w+", texto) if len(p) >= 3]
        if not palavras:
            return []

        todas = self.listar(limite=50)
        pontuadas: List[tuple[int, Dict[str, Any]]] = []

        for mem in todas:
            score = 0
            alvo = f"{mem['chave']} {mem['conteudo']} {mem.get('tags', '')}".lower()
            for p in palavras:
                if p in alvo:
                    score += 1
            if score > 0:
                pontuadas.append((score, mem))

        pontuadas.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in pontuadas[:limite]]

    def exportar_json(self) -> str:
        memorias = self.listar(limite=1000)
        return json.dumps(memorias, indent=2, ensure_ascii=False)

    def importar_json(self, json_str: str) -> int:
        dados = json.loads(json_str)
        if not isinstance(dados, list):
            raise ValueError("Formato de exportação inválido, esperava lista.")
        importados = 0
        for item in dados:
            if isinstance(item, dict) and "conteudo" in item:
                self.salvar(
                    conteudo=item["conteudo"],
                    chave=item.get("chave"),
                    categoria=item.get("categoria", "geral"),
                    tags=item.get("tags", ""),
                )
                importados += 1
        return importados


memoria_persistencia = GerenciadorMemoria()
