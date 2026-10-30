"""Base de conhecimento documental local, com referências aos arquivos originais."""
from __future__ import annotations

import hashlib
import html.parser
import re
import sqlite3
import shutil
import subprocess
import threading
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJETO_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJETO_DIR / "data" / "base_conhecimento.db"
EXTENSOES_SUPORTADAS = {
    ".txt", ".md", ".rst", ".csv", ".json", ".py", ".yaml", ".yml",
    ".html", ".htm", ".pdf", ".docx", ".odt",
}
TAMANHO_MAXIMO_BYTES = 10 * 1024 * 1024


class _ExtratorHTML(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.trechos: List[str] = []
        self._ignorar = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._ignorar += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._ignorar:
            self._ignorar -= 1

    def handle_data(self, data: str) -> None:
        if not self._ignorar and data.strip():
            self.trechos.append(data.strip())


def _extrair_office(caminho: Path) -> str:
    membro, namespace, tags = (
        ("word/document.xml", "http://schemas.openxmlformats.org/wordprocessingml/2006/main", {"t", "tab", "br"})
        if caminho.suffix.lower() == ".docx"
        else ("content.xml", "urn:oasis:names:tc:opendocument:xmlns:text:1.0", {"p", "h", "span", "tab"})
    )
    try:
        with zipfile.ZipFile(caminho) as pacote:
            info = pacote.getinfo(membro)
            if info.file_size > TAMANHO_MAXIMO_BYTES:
                raise ValueError("O conteúdo extraído do documento excede o limite de 10 MB.")
            xml = pacote.read(membro)
        raiz = ET.fromstring(xml)
    except (KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise ValueError("O documento Office está inválido ou incompleto.") from exc
    saida = []
    for elemento in raiz.iter():
        local = elemento.tag.rsplit("}", 1)[-1]
        if local in tags:
            if local in {"tab", "br"}:
                saida.append("\n" if local == "br" else "\t")
            elif elemento.text:
                saida.append(elemento.text)
            if local in {"p", "h"}:
                saida.append("\n")
    return "".join(saida)


class BaseConhecimento:
    """Indexa texto de arquivos autorizados sem movê-los de seu local original."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._lock, self._conexao() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS documentos (
                    id TEXT PRIMARY KEY,
                    caminho TEXT NOT NULL UNIQUE,
                    nome TEXT NOT NULL,
                    extensao TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    tamanho_bytes INTEGER NOT NULL,
                    modificado_ns INTEGER NOT NULL,
                    conteudo TEXT NOT NULL,
                    indexado_em TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_documentos_nome ON documentos(nome)")

    def _conexao(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _validar(caminho: Path, conteudo: str) -> bytes:
        if caminho.suffix.lower() not in EXTENSOES_SUPORTADAS:
            raise ValueError("Formato não suportado; use texto, Markdown, CSV, JSON, Python, YAML, HTML, PDF, DOCX ou ODT.")
        dados = conteudo.encode("utf-8")
        if len(dados) > TAMANHO_MAXIMO_BYTES:
            raise ValueError("O documento excede o limite de 10 MB.")
        if not conteudo.strip():
            raise ValueError("O documento está vazio.")
        return dados

    def indexar_arquivo(self, caminho: Path) -> Dict[str, Any]:
        caminho = caminho.resolve(strict=True)
        if not caminho.is_file():
            raise ValueError("O caminho não aponta para um arquivo.")
        stat = caminho.stat()
        if stat.st_size > TAMANHO_MAXIMO_BYTES:
            raise ValueError("O documento excede o limite de 10 MB.")
        extensao = caminho.suffix.lower()
        if extensao in {".docx", ".odt"}:
            conteudo = _extrair_office(caminho)
        elif extensao in {".html", ".htm"}:
            extrator = _ExtratorHTML()
            extrator.feed(caminho.read_text(encoding="utf-8"))
            conteudo = "\n".join(extrator.trechos)
        elif extensao == ".pdf":
            binario = shutil.which("pdftotext")
            if not binario:
                raise ValueError("Para indexar PDF, instale o utilitário poppler-utils (pdftotext) no sistema.")
            try:
                processo = subprocess.run(
                    [binario, "-f", "1", "-l", "100", "-layout", str(caminho), "-"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=20, check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ValueError("A extração do PDF excedeu 20 segundos.") from exc
            if processo.returncode != 0:
                raise ValueError("Não foi possível extrair texto deste PDF.")
            conteudo = processo.stdout
        else:
            conteudo = caminho.read_text(encoding="utf-8")
        return self.indexar_texto(caminho, conteudo, stat.st_mtime_ns)

    def indexar_texto(self, caminho: Path, conteudo: str, modificado_ns: Optional[int] = None) -> Dict[str, Any]:
        caminho = Path(caminho).resolve()
        dados = self._validar(caminho, conteudo)
        sha = hashlib.sha256(dados).hexdigest()
        identificador = hashlib.sha256(str(caminho).encode("utf-8")).hexdigest()[:24]
        agora = datetime.now().astimezone().isoformat(timespec="seconds")
        tamanho = len(dados)
        modificado_ns = int(modificado_ns or 0)
        with self._lock, self._conexao() as conn:
            conn.execute("""
                INSERT INTO documentos (id,caminho,nome,extensao,sha256,tamanho_bytes,modificado_ns,conteudo,indexado_em)
                VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(caminho) DO UPDATE SET
                    nome=excluded.nome, extensao=excluded.extensao, sha256=excluded.sha256,
                    tamanho_bytes=excluded.tamanho_bytes, modificado_ns=excluded.modificado_ns,
                    conteudo=excluded.conteudo, indexado_em=excluded.indexado_em
            """, (identificador, str(caminho), caminho.name, caminho.suffix.lower(), sha,
                  tamanho, modificado_ns, conteudo, agora))
            conn.commit()
        return {"id": identificador, "caminho": str(caminho), "nome": caminho.name,
                "extensao": caminho.suffix.lower(), "sha256": sha,
                "tamanho_bytes": tamanho, "indexado_em": agora}

    def listar(self, limite: int = 100) -> List[Dict[str, Any]]:
        with self._lock, self._conexao() as conn:
            rows = conn.execute(
                "SELECT id,caminho,nome,extensao,sha256,tamanho_bytes,modificado_ns,indexado_em FROM documentos ORDER BY indexado_em DESC LIMIT ?",
                (max(1, min(int(limite), 500)),),
            ).fetchall()
            return [dict(row) for row in rows]

    def buscar(self, termo: str, limite: int = 5) -> List[Dict[str, Any]]:
        termos = list(dict.fromkeys(re.findall(r"[\w-]{2,}", str(termo or "").casefold())))
        termos = [t for t in termos if t not in {"para", "com", "uma", "que", "sobre", "qual", "como", "the", "and"}]
        if not termos:
            return []
        where = " OR ".join("lower(conteudo) LIKE ?" for _ in termos)
        criterios = " + ".join("CASE WHEN lower(conteudo) LIKE ? THEN 1 ELSE 0 END" for _ in termos)
        buscas = [f"%{t}%" for t in termos]
        params = buscas + buscas + [max(1, min(int(limite), 20))]
        with self._lock, self._conexao() as conn:
            rows = conn.execute(
                f"SELECT id,caminho,nome,sha256,conteudo,indexado_em,({criterios}) AS relevancia FROM documentos WHERE {where} ORDER BY relevancia DESC,indexado_em DESC LIMIT ?",
                params,
            ).fetchall()
        resultados = []
        for row in rows:
            conteudo = row["conteudo"]
            match = re.search(re.escape(termos[0]), conteudo, flags=re.IGNORECASE)
            inicio = max(0, (match.start() if match else 0) - 240)
            trecho = conteudo[inicio:inicio + 900].strip()
            resultados.append({"id": row["id"], "caminho": row["caminho"], "nome": row["nome"],
                               "sha256": row["sha256"], "indexado_em": row["indexado_em"], "trecho": trecho})
        return resultados

    def buscar_relevante(self, termo: str, limite: int = 3) -> List[Dict[str, Any]]:
        return self.buscar(termo, limite)

    def excluir(self, identificador: str) -> bool:
        with self._lock, self._conexao() as conn:
            cursor = conn.execute("DELETE FROM documentos WHERE id=?", (identificador,))
            conn.commit()
            return cursor.rowcount > 0


base_conhecimento = BaseConhecimento()
