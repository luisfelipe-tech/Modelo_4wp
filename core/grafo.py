"""
core/grafo.py - Gerenciador do Grafo de Conhecimento do J.A.R.V.I.S.
Conecta persistência real em SQLite, representando nós de subsistemas,
entidades do usuário, configurações, memórias e ferramentas.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJETO_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJETO_DIR / "data" / "grafo.db"


class GrafoConhecimento:
    """Gerencia nós e relações do grafo de conhecimento persistente."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._inicializar_banco()
        self._semear_dados_iniciais_reais()

    def _obter_conexao(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _inicializar_banco(self) -> None:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS nos (
                    id TEXT PRIMARY KEY,
                    nome TEXT NOT NULL,
                    tipo TEXT NOT NULL,
                    descricao TEXT DEFAULT '',
                    propriedades TEXT DEFAULT '{}',
                    criado_em TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS arestas (
                    id TEXT PRIMARY KEY,
                    origem TEXT NOT NULL,
                    destino TEXT NOT NULL,
                    tipo TEXT NOT NULL,
                    peso REAL DEFAULT 1.0,
                    propriedades TEXT DEFAULT '{}',
                    FOREIGN KEY(origem) REFERENCES nos(id) ON DELETE CASCADE,
                    FOREIGN KEY(destino) REFERENCES nos(id) ON DELETE CASCADE
                )
                """
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_nos_tipo ON nos(tipo)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_arestas_origem ON arestas(origem)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_arestas_destino ON arestas(destino)")
            conn.commit()

    def _semear_dados_iniciais_reais(self) -> None:
        """Semeia as entidades REAIS da arquitetura e ambiente operacional do Jarvis."""
        nos_iniciais = [
            (
                "usuario_felipe",
                "Felipe",
                "Usuario",
                "Usuário administrador e operador principal do sistema.",
                {"so": "Linux Mint", "privilegio": "Administrador", "voz": "Cadastrada"},
            ),
            (
                "jarvis_core",
                "J.A.R.V.I.S. Core",
                "Sistema",
                "Núcleo unificado de coordenação, eventos e execução.",
                {"versao": "Mark VII", "framework": "FastAPI + WebSocket", "estado": "Ativo"},
            ),
            (
                "orbe_hud",
                "Orbe & HUD",
                "Interface",
                "Interface gráfica visual com orbe animada 3D e telemetria.",
                {"motor": "HTML5 Canvas 2D", "fps": 30, "paleta": "Laranja/Âmbar"},
            ),
            (
                "modulo_stt",
                "Transcrição de Voz (STT)",
                "Audio",
                "Módulo de captura de microfone e transcrição para português.",
                {"local": "faster-whisper (base)", "nuvem": "Groq Whisper API", "sr": "16kHz"},
            ),
            (
                "modulo_tts",
                "Síntese Vocal (TTS)",
                "Audio",
                "Síntese neural de fala local e respostas em tempo real.",
                {"motor": "Piper neural offline", "modelo": "pt_BR-faber-medium", "fallback": "espeak-ng"},
            ),
            (
                "biometria_voz",
                "Autenticação Biométrica",
                "Seguranca",
                "Verificação contínua da identidade vocal do usuário.",
                {"modelo": "ECAPA-TDNN", "amostras": "Minha-voz/", "status": "Ativo"},
            ),
            (
                "roteador_llm",
                "Roteador Inteligente",
                "IA",
                "Distribuição de raciocínio com fallback automático.",
                {"primario": "Groq", "secundario": "Gemini", "terciario": "OpenRouter", "offline": "Ollama"},
            ),
            (
                "automacao_linux",
                "Automação Linux",
                "Automacao",
                "Execução controlada de aplicativos, terminal e arquivos.",
                {"ambiente": "Linux Mint", "modo_seguro": True, "confirmacao_critica": True},
            ),
            (
                "memoria_sqlite",
                "Memória Persistente",
                "Armazenamento",
                "Banco de dados relacional local para retenção de fatos explícitos.",
                {"tipo": "SQLite", "arquivo": "data/jarvis_memoria.db"},
            ),
            (
                "pesquisa_web",
                "Pesquisa & Imagens",
                "Ferramenta",
                "Busca na web e recuperação de imagens reais verificadas.",
                {"motor": "DuckDuckGo / Wikimedia API", "exibicao": "Automática/Demanda"},
            ),
        ]

        arestas_iniciais = [
            ("usuario_felipe", "jarvis_core", "comanda", 1.0, {"canal": "voz/texto"}),
            ("jarvis_core", "orbe_hud", "renderiza", 1.0, {"telemetria": "tempo_real"}),
            ("usuario_felipe", "modulo_stt", "fala_para", 1.0, {"entrada": "microfone"}),
            ("modulo_stt", "biometria_voz", "verifica", 1.0, {"metrica": "cosseno"}),
            ("modulo_stt", "jarvis_core", "envia_transcricao", 1.0, {"idioma": "pt-BR"}),
            ("jarvis_core", "roteador_llm", "solicita_raciocinio", 1.0, {"fallback": "habilitado"}),
            ("jarvis_core", "modulo_tts", "solicita_fala", 1.0, {"resumo": "2-3 frases"}),
            ("modulo_tts", "usuario_felipe", "reproduz_audio", 1.0, {"saida": "alto-falantes"}),
            ("jarvis_core", "automacao_linux", "aciona_ferramentas", 1.0, {"politica": "permissiva_controlada"}),
            ("jarvis_core", "memoria_sqlite", "grava_e_consulta", 1.0, {"persistencia": "local"}),
            ("jarvis_core", "pesquisa_web", "busca_informacoes", 1.0, {"multimodal": "imagens_e_texto"}),
        ]

        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

            for no_id, nome, tipo, desc, prop in nos_iniciais:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO nos (id, nome, tipo, descricao, propriedades, criado_em)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (no_id, nome, tipo, desc, json.dumps(prop, ensure_ascii=False), agora),
                )

            for orig, dest, tipo, peso, prop in arestas_iniciais:
                aresta_id = f"{orig}__{tipo}__{dest}"
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO arestas (id, origem, destino, tipo, peso, propriedades)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (aresta_id, orig, dest, tipo, peso, json.dumps(prop, ensure_ascii=False)),
                )
            conn.commit()

    def obter_grafo(self) -> Dict[str, Any]:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM nos")
            nos = []
            for row in cursor.fetchall():
                d = dict(row)
                try:
                    d["propriedades"] = json.loads(d["propriedades"])
                except Exception:
                    d["propriedades"] = {}
                nos.append(d)

            cursor.execute("SELECT * FROM arestas")
            arestas = []
            for row in cursor.fetchall():
                d = dict(row)
                try:
                    d["propriedades"] = json.loads(d["propriedades"])
                except Exception:
                    d["propriedades"] = {}
                arestas.append(d)

            return {"nos": nos, "arestas": arestas}

    def adicionar_no(
        self,
        no_id: str,
        nome: str,
        tipo: str,
        descricao: str = "",
        propriedades: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        props = propriedades or {}
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO nos (id, nome, tipo, descricao, propriedades, criado_em)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    nome=excluded.nome,
                    tipo=excluded.tipo,
                    descricao=excluded.descricao,
                    propriedades=excluded.propriedades
                """,
                (no_id, nome, tipo, descricao, json.dumps(props, ensure_ascii=False), agora),
            )
            conn.commit()
            return {"id": no_id, "nome": nome, "tipo": tipo, "descricao": descricao, "propriedades": props}

    def adicionar_aresta(
        self,
        origem: str,
        destino: str,
        tipo: str,
        peso: float = 1.0,
        propriedades: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        aresta_id = f"{origem}__{tipo}__{destino}"
        props = propriedades or {}
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO arestas (id, origem, destino, tipo, peso, propriedades)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    tipo=excluded.tipo,
                    peso=excluded.peso,
                    propriedades=excluded.propriedades
                """,
                (aresta_id, origem, destino, tipo, peso, json.dumps(props, ensure_ascii=False)),
            )
            conn.commit()
            return {"id": aresta_id, "origem": origem, "destino": destino, "tipo": tipo, "peso": peso}

    def remover_no(self, no_id: str) -> bool:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM arestas WHERE origem = ? OR destino = ?", (no_id, no_id))
            cursor.execute("DELETE FROM nos WHERE id = ?", (no_id,))
            removido = cursor.rowcount > 0
            conn.commit()
            return removido

    def remover_aresta(self, aresta_id: str) -> bool:
        with self._lock, self._obter_conexao() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM arestas WHERE id = ?", (aresta_id,))
            removido = cursor.rowcount > 0
            conn.commit()
            return removido

    def sincronizar_memoria(self, memoria_id: int, chave: str, categoria: str, conteudo: str) -> None:
        """Cria ou atualiza um nó no grafo para a memória salva."""
        no_id = f"mem_{memoria_id}"
        nome = f"Memória: {chave}"
        desc = conteudo[:120] + ("..." if len(conteudo) > 120 else "")
        self.adicionar_no(
            no_id=no_id,
            nome=nome,
            tipo="Memória",
            descricao=desc,
            propriedades={"id": memoria_id, "chave": chave, "categoria": categoria},
        )
        self.adicionar_aresta(
            origem="memoria_sqlite",
            destino=no_id,
            tipo="armazena",
            peso=0.8,
        )
        self.adicionar_aresta(
            origem="usuario_felipe",
            destino=no_id,
            tipo="lembrou",
            peso=0.9,
        )


grafo_conhecimento = GrafoConhecimento()
