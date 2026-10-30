"""
interface/servidor.py - Servidor local seguro FastAPI + WebSocket para a interface HUD.
Escuta estritamente em 127.0.0.1 com autenticação por token de sessão efêmero.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import inspect
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from core.auditoria import auditoria
from core.config_loader import ConfigManager
from core.eventos import barramento

WEB_DIR = Path(__file__).resolve().parent / "web"


class ServidorHUD:
    """Gerencia a aplicação FastAPI e conexões WebSocket da interface HUD."""

    def __init__(
        self,
        token_sessao: Optional[str] = None,
        cerebro: Optional[Any] = None,
        despachante_mensagem: Optional[Callable[[str], str]] = None,
        gerenciador_memoria: Optional[Any] = None,
    ):
        self.token_sessao = token_sessao or secrets.token_urlsafe(24)
        self.cerebro = cerebro
        self.despachante_mensagem = despachante_mensagem
        if gerenciador_memoria is None:
            from core.memoria import memoria_persistencia
            gerenciador_memoria = memoria_persistencia
        self.memoria = gerenciador_memoria
        conversas = self.memoria.listar_conversas(limite=1)
        conversa_atual = conversas[0] if conversas else self.memoria.criar_conversa()
        self._conversa_atual_id = int(conversa_atual["id"])
        self._lock_conversa = threading.Lock()
        self.conexoes_ativas: Set[WebSocket] = set()
        self._desinscrever_bus: Optional[Callable[[], None]] = None
        self._loop_eventos: Optional[asyncio.AbstractEventLoop] = None
        self._pausar_metricas: bool = False  # Pausa coleta quando janela está oculta
        self._tarefas: Set["asyncio.Task[Any]"] = set()
        self._lock_requisicao_fallback = threading.Lock()
        self._requisicao_fallback: Optional[threading.Event] = None
        self._lock_duplicata = threading.Lock()
        self._requisicoes_recebidas: Dict[str, float] = {}
        self._ultima_mensagem_texto: Optional[str] = None
        self._ultima_mensagem_ts = 0.0

        @asynccontextmanager
        async def lifespan(_app):
            from core.automacoes import gestor_automacoes
            gestor_automacoes.iniciar_agendador()
            try:
                yield
            finally:
                gestor_automacoes.parar_agendador()

        self.app = FastAPI(title="J.A.R.V.I.S. HUD Interface", docs_url=None, redoc_url=None, lifespan=lifespan)
        self._configurar_rotas()
        try:
            from core.tarefas import tarefas_verificadas
            recentes = tarefas_verificadas.listar(1)
            if recentes:
                tarefas_verificadas.publicar(recentes[0]["id"])
        except Exception as exc:
            auditoria.registrar("tarefas_persistentes_indisponiveis", {"erro": type(exc).__name__}, sucesso=False)

    def _configurar_rotas(self):
        # 1. Verificação de segurança de host local
        @self.app.middleware("http")
        async def verificar_host_local(request: Request, call_next):
            client_ip = request.client.host if request.client else ""
            if client_ip not in ["127.0.0.1", "localhost", "::1", "testclient"]:
                return HTMLResponse(content="Acesso restrito ao computador local.", status_code=403)
            return await call_next(request)

        # 2. Servir a página principal injetando o token de sessão
        @self.app.get("/", response_class=HTMLResponse)
        async def index(token: Optional[str] = Query(None)):
            if token != self.token_sessao:
                return HTMLResponse(content="Acesso negado.", status_code=403)
            index_path = WEB_DIR / "index.html"
            if not index_path.exists():
                return HTMLResponse("<h1>J.A.R.V.I.S. HUD em inicialização...</h1>")

            conteudo = index_path.read_text(encoding="utf-8")
            # Links com token antigo também carregam a sessão atual; o token do
            # WebSocket é sempre injetado aqui e a rota só aceita clientes locais.
            conteudo = conteudo.replace("__TOKEN_SESSAO__", self.token_sessao)
            return HTMLResponse(content=conteudo)

        # 3. Endpoint WebSocket seguro
        @self.app.websocket("/ws")
        async def websocket_endpoint(websocket: WebSocket, token: Optional[str] = Query(None)):
            # Validar cliente local e token de sessão
            client_host = websocket.client.host if websocket.client else ""
            if client_host not in ["127.0.0.1", "localhost", "::1", "testclient"]:
                await websocket.close(code=4003)
                return

            if token != self.token_sessao:
                await websocket.close(code=4003)
                return

            await websocket.accept()
            self.conexoes_ativas.add(websocket)

            try:
                # Estado e mensagens persistidas são reenviados após cada reconexão.
                snapshot = barramento.obter_snapshot()
                rate_tracker = getattr(self.cerebro, "rate_tracker", None)
                if rate_tracker is not None:
                    snapshot["uso_do_dia"] = rate_tracker.obter_uso_hoje()
                await websocket.send_text(json.dumps({"tipo": "snapshot", "dados": snapshot}))
                with self._lock_conversa:
                    conversa_id = self._conversa_atual_id
                await websocket.send_text(json.dumps({
                    "tipo": "historico_conversa",
                    "dados": self.memoria.obter_mensagens(conversa_id, limite=100),
                }, ensure_ascii=False))

                while True:
                    texto = await websocket.receive_text()
                    try:
                        msg = json.loads(texto)
                    except json.JSONDecodeError:
                        continue
                    if msg.get("tipo") == "ping":
                        await websocket.send_text(json.dumps({"tipo": "pong"}))
                        continue
                    # Cada mensagem roda numa tarefa própria: uma resposta lenta (LLM, internet)
                    # não impede de receber o próximo clique, como "Cancelar tudo".
                    tarefa = asyncio.create_task(self._tratar_mensagem_cliente_seguro(msg, websocket))
                    self._tarefas.add(tarefa)
                    tarefa.add_done_callback(self._tarefas.discard)
            except WebSocketDisconnect:
                self.conexoes_ativas.discard(websocket)
            except Exception:
                self.conexoes_ativas.discard(websocket)

        # --- API: Grafo de Conhecimento ---
        @self.app.get("/api/grafo")
        async def api_obter_grafo():
            from core.grafo import grafo_conhecimento
            return grafo_conhecimento.obter_grafo()

        @self.app.post("/api/grafo/nos")
        async def api_adicionar_no(dados: Dict[str, Any]):
            import uuid
            from core.grafo import grafo_conhecimento
            nome = str(dados.get("nome") or "").strip()
            tipo = str(dados.get("tipo") or "").strip()
            if not nome or not tipo:
                raise HTTPException(status_code=400, detail="Nome e tipo são obrigatórios.")
            no_id = f"no_{uuid.uuid4().hex}"
            return grafo_conhecimento.adicionar_no(
                no_id=no_id,
                nome=nome,
                tipo=tipo,
                descricao=dados.get("descricao", ""),
                propriedades=dados.get("propriedades", {}),
            )

        @self.app.put("/api/grafo/nos/{no_id}")
        async def api_editar_no(no_id: str, dados: Dict[str, Any]):
            from core.grafo import grafo_conhecimento
            try:
                atualizado = grafo_conhecimento.editar_no(
                    no_id, str(dados.get("nome") or ""), str(dados.get("tipo") or ""),
                    str(dados.get("descricao") or ""), dados.get("propriedades") or {},
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            if atualizado is None:
                raise HTTPException(status_code=404, detail="Nó não encontrado.")
            return atualizado

        @self.app.delete("/api/grafo/nos/{no_id}")
        async def api_remover_no(no_id: str):
            from core.grafo import grafo_conhecimento
            sucesso = grafo_conhecimento.remover_no(no_id)
            return {"sucesso": sucesso}

        @self.app.post("/api/grafo/arestas")
        async def api_adicionar_aresta(dados: Dict[str, Any]):
            import sqlite3
            from core.grafo import grafo_conhecimento
            origem = str(dados.get("origem") or "")
            destino = str(dados.get("destino") or "")
            tipo = str(dados.get("tipo") or "").strip()
            if not origem or not destino or not tipo:
                raise HTTPException(status_code=400, detail="Origem, destino e tipo são obrigatórios.")
            try:
                return grafo_conhecimento.adicionar_aresta(
                    origem, destino, tipo, float(dados.get("peso", 1.0)), dados.get("propriedades") or {}
                )
            except (sqlite3.IntegrityError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"Relação inválida: {type(exc).__name__}.")

        @self.app.put("/api/grafo/arestas/{aresta_id:path}")
        async def api_editar_aresta(aresta_id: str, dados: Dict[str, Any]):
            import sqlite3
            from core.grafo import grafo_conhecimento
            try:
                atualizada = grafo_conhecimento.editar_aresta(
                    aresta_id, str(dados.get("origem") or ""), str(dados.get("destino") or ""),
                    str(dados.get("tipo") or ""), float(dados.get("peso", 1.0)),
                    dados.get("propriedades") or {},
                )
            except (sqlite3.IntegrityError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"Relação inválida: {type(exc).__name__}.")
            if atualizada is None:
                raise HTTPException(status_code=404, detail="Relação não encontrada.")
            return atualizada

        @self.app.delete("/api/grafo/arestas/{aresta_id:path}")
        async def api_remover_aresta(aresta_id: str):
            from core.grafo import grafo_conhecimento
            return {"sucesso": grafo_conhecimento.remover_aresta(aresta_id)}

        @self.app.get("/api/grafo/historico")
        async def api_historico_grafo(limite: int = 100):
            from core.grafo import grafo_conhecimento
            return grafo_conhecimento.obter_historico(limite)

        # --- API: Memória Persistente ---
        @self.app.get("/api/memorias")
        async def api_listar_memorias(categoria: Optional[str] = None, busca: Optional[str] = None):
            from core.memoria import memoria_persistencia
            return memoria_persistencia.listar(categoria=categoria, busca=busca)

        @self.app.post("/api/memorias")
        async def api_salvar_memoria(dados: Dict[str, Any]):
            from core.memoria import memoria_persistencia
            conteudo = dados.get("conteudo", "").strip()
            if not conteudo:
                raise HTTPException(status_code=400, detail="Conteúdo é obrigatório.")
            res = memoria_persistencia.salvar(
                conteudo=conteudo,
                chave=dados.get("chave"),
                categoria=dados.get("categoria", "geral"),
                tags=dados.get("tags", ""),
            )
            return res

        @self.app.put("/api/memorias/{memoria_id}")
        async def api_atualizar_memoria(memoria_id: int, dados: Dict[str, Any]):
            from core.memoria import memoria_persistencia
            conteudo = dados.get("conteudo", "").strip()
            if not conteudo:
                raise HTTPException(status_code=400, detail="Conteúdo é obrigatório.")
            sucesso = memoria_persistencia.atualizar(
                memoria_id=memoria_id,
                conteudo=conteudo,
                chave=dados.get("chave"),
                categoria=dados.get("categoria"),
                tags=dados.get("tags"),
            )
            return {"sucesso": sucesso}

        @self.app.delete("/api/memorias/{memoria_id}")
        async def api_excluir_memoria(memoria_id: int):
            from core.memoria import memoria_persistencia
            sucesso = memoria_persistencia.excluir(memoria_id)
            return {"sucesso": sucesso}

        @self.app.get("/api/conversas")
        async def api_listar_conversas(busca: str = ""):
            buscar = getattr(self.memoria, "buscar_conversas", None)
            if busca.strip() and callable(buscar):
                return buscar(busca)
            return self.memoria.listar_conversas()

        @self.app.post("/api/conversas")
        async def api_criar_conversa(dados: Dict[str, Any]):
            conversa = self.memoria.criar_conversa(dados.get("titulo", "Nova conversa"))
            with self._lock_conversa:
                self._conversa_atual_id = int(conversa["id"])
            sessao_voz = getattr(self.cerebro, "sessao_voz", None)
            if sessao_voz is not None:
                sessao_voz._conversa_atual_id = int(conversa["id"])
            return conversa

        @self.app.put("/api/conversas/{conversa_id}")
        async def api_renomear_conversa(conversa_id: int, dados: Dict[str, Any]):
            sucesso = self.memoria.renomear_conversa(conversa_id, dados.get("titulo", ""))
            return {"sucesso": sucesso}

        @self.app.post("/api/conversas/{conversa_id}/ativar")
        async def api_ativar_conversa(conversa_id: int):
            conversas = self.memoria.listar_conversas(limite=10000)
            conversa = next((c for c in conversas if int(c["id"]) == conversa_id), None)
            if conversa is None:
                raise HTTPException(status_code=404, detail="Conversa não encontrada.")
            with self._lock_conversa:
                self._conversa_atual_id = conversa_id
            sessao_voz = getattr(self.cerebro, "sessao_voz", None)
            if sessao_voz is not None:
                sessao_voz._conversa_atual_id = conversa_id
            return {
                "conversa": conversa,
                "mensagens": self.memoria.obter_mensagens(conversa_id, limite=500),
            }

        @self.app.delete("/api/conversas/{conversa_id}")
        async def api_excluir_conversa(conversa_id: int):
            sucesso = self.memoria.excluir_conversa(conversa_id)
            with self._lock_conversa:
                if sucesso and self._conversa_atual_id == conversa_id:
                    conversas = self.memoria.listar_conversas(limite=1)
                    atual = conversas[0] if conversas else self.memoria.criar_conversa()
                    self._conversa_atual_id = int(atual["id"])
                    sessao_voz = getattr(self.cerebro, "sessao_voz", None)
                    if sessao_voz is not None:
                        sessao_voz._conversa_atual_id = int(atual["id"])
            return {"sucesso": sucesso}

        @self.app.get("/api/conversas/{conversa_id}/mensagens")
        async def api_obter_mensagens(conversa_id: int):
            return self.memoria.obter_mensagens(conversa_id)

        @self.app.get("/api/memorias/exportar")
        async def api_exportar_memorias():
            from core.memoria import memoria_persistencia
            return HTMLResponse(content=memoria_persistencia.exportar_json(), media_type="application/json")

        # --- API: Pesquisa Web & Imagens ---
        @self.app.get("/api/pesquisa")
        async def api_pesquisar(q: str = Query(..., min_length=1)):
            from core.pesquisa_web import pesquisador_web
            return pesquisador_web.formatar_resumo_com_imagens(q)

        # --- API: Base documental local autorizada ---
        @self.app.get("/api/conhecimento/documentos")
        async def api_listar_documentos():
            from core.base_conhecimento import base_conhecimento
            return base_conhecimento.listar()

        @self.app.get("/api/conhecimento/busca")
        async def api_buscar_documentos(q: str = Query(..., min_length=1)):
            from core.base_conhecimento import base_conhecimento
            return base_conhecimento.buscar(q, limite=10)

        @self.app.post("/api/conhecimento/documentos")
        async def api_indexar_documento(dados: Dict[str, Any]):
            from core.base_conhecimento import base_conhecimento
            caminho = str(dados.get("caminho") or "").strip()
            if not caminho:
                raise HTTPException(status_code=400, detail="Caminho do documento é obrigatório.")
            arquivo = self._resolver_arquivo_usuario(caminho)
            try:
                loop = asyncio.get_running_loop()
                resultado = await loop.run_in_executor(None, base_conhecimento.indexar_arquivo, arquivo)
            except (ValueError, UnicodeDecodeError) as exc:
                raise HTTPException(status_code=415 if isinstance(exc, UnicodeDecodeError) else 400, detail=str(exc))
            except OSError:
                raise HTTPException(status_code=400, detail="Não foi possível ler o documento autorizado.")
            try:
                from core.grafo import grafo_conhecimento
                grafo_conhecimento.adicionar_no(
                    no_id=f"documento_{resultado['id']}", nome=resultado["nome"], tipo="documento",
                    descricao=f"Documento local indexado: {resultado['caminho']}",
                    propriedades={k: resultado[k] for k in ("caminho", "sha256", "tamanho_bytes", "indexado_em")},
                )
            except Exception:
                pass  # O índice documental continua funcional sem persistência opcional no grafo.
            barramento.publicar("conhecimento_documento", {k: resultado[k] for k in ("id", "nome", "sha256", "indexado_em")})
            return resultado

        @self.app.delete("/api/conhecimento/documentos/{documento_id}")
        async def api_excluir_documento(documento_id: str):
            from core.base_conhecimento import base_conhecimento
            removido = base_conhecimento.excluir(documento_id)
            if removido:
                try:
                    from core.grafo import grafo_conhecimento
                    grafo_conhecimento.remover_no(f"documento_{documento_id}")
                except Exception:
                    pass
            return {"sucesso": removido}

        # --- API: relatórios locais de execução ---
        @self.app.get("/api/tarefas")
        async def api_listar_tarefas(limite: int = 50):
            from core.tarefas import tarefas_verificadas
            return tarefas_verificadas.listar(limite)

        @self.app.post("/api/tarefas/{tarefa_id}/pausar")
        async def api_pausar_tarefa(tarefa_id: str):
            from core.tarefas import tarefas_verificadas
            try:
                return tarefas_verificadas.pausar(tarefa_id)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc))

        @self.app.post("/api/tarefas/{tarefa_id}/cancelar")
        async def api_cancelar_tarefa(tarefa_id: str):
            from core.tarefas import tarefas_verificadas
            try:
                return tarefas_verificadas.cancelar(tarefa_id)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc))

        @self.app.post("/api/tarefas/{tarefa_id}/retomar")
        async def api_retomar_tarefa(tarefa_id: str):
            from core.tarefas import tarefas_verificadas
            try:
                loop = asyncio.get_running_loop()
                return await loop.run_in_executor(None, lambda: tarefas_verificadas.confirmar(tarefa_id, retomar=True))
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc))

        @self.app.get("/api/execucoes")
        async def api_listar_execucoes(limite: int = 50):
            from core.execucoes import registro_execucoes
            return registro_execucoes.listar(limite)

        @self.app.get("/api/execucoes/{execucao_id}/relatorio")
        async def api_relatorio_execucao(execucao_id: str):
            from core.execucoes import registro_execucoes
            relatorio = registro_execucoes.relatorio(execucao_id)
            if relatorio is None:
                raise HTTPException(status_code=404, detail="Execução não encontrada.")
            return {"id": execucao_id, "relatorio": relatorio}

        @self.app.delete("/api/execucoes/{execucao_id}")
        async def api_excluir_execucao(execucao_id: str):
            from core.execucoes import registro_execucoes
            return {"sucesso": registro_execucoes.excluir(execucao_id)}

        # --- API: automações locais somente leitura ---
        @self.app.get("/api/automacoes")
        async def api_listar_automacoes():
            from core.automacoes import gestor_automacoes
            return gestor_automacoes.listar()

        @self.app.post("/api/automacoes")
        async def api_criar_automacao(dados: Dict[str, Any]):
            from core.automacoes import gestor_automacoes
            ativa = dados.get("habilitada", True)
            if not isinstance(ativa, bool):
                raise HTTPException(status_code=400, detail="habilitada deve ser verdadeiro ou falso.")
            try:
                return gestor_automacoes.criar(
                    dados.get("nome", ""), dados.get("tipo", ""), dados.get("intervalo_segundos", 3600),
                    ativa,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))

        @self.app.put("/api/automacoes/{automacao_id}")
        async def api_editar_automacao(automacao_id: int, dados: Dict[str, Any]):
            from core.automacoes import gestor_automacoes
            if "habilitada" in dados and not isinstance(dados["habilitada"], bool):
                raise HTTPException(status_code=400, detail="habilitada deve ser verdadeiro ou falso.")
            try:
                automacao = gestor_automacoes.editar(
                    automacao_id, nome=dados.get("nome"), habilitada=dados.get("habilitada"),
                    intervalo_segundos=dados.get("intervalo_segundos"),
                )
            except (ValueError, TypeError) as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            if automacao is None:
                raise HTTPException(status_code=404, detail="Automação não encontrada.")
            return automacao

        @self.app.delete("/api/automacoes/{automacao_id}")
        async def api_excluir_automacao(automacao_id: int):
            from core.automacoes import gestor_automacoes
            return {"sucesso": gestor_automacoes.excluir(automacao_id)}

        @self.app.post("/api/automacoes/{automacao_id}/executar")
        async def api_executar_automacao(automacao_id: int):
            from core.automacoes import gestor_automacoes
            try:
                return gestor_automacoes.executar(automacao_id)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc))
            except RuntimeError as exc:
                raise HTTPException(status_code=409, detail=str(exc))

        @self.app.get("/api/automacoes/{automacao_id}/historico")
        async def api_historico_automacao(automacao_id: int, limite: int = 30):
            from core.automacoes import gestor_automacoes
            if gestor_automacoes.obter(automacao_id) is None:
                raise HTTPException(status_code=404, detail="Automação não encontrada.")
            return gestor_automacoes.historico(automacao_id, limite)

        # --- API: catálogo de extensões confiáveis ---
        @self.app.get("/api/extensoes")
        async def api_listar_extensoes():
            from core.extensoes import registro_extensoes
            return registro_extensoes.listar()

        # --- API: Sistema e Permissões ---
        @self.app.get("/api/sistema/status")
        async def api_status_sistema():
            from ferramentas.sistema_linux import ferramentas_linux
            status = ferramentas_linux.obter_status_hardware()
            status["processos"] = ferramentas_linux.obter_processos(limite=8)
            return status

        @self.app.get("/api/sistema/permissoes")
        async def api_obter_permissoes():
            cfg_mgr = getattr(self.cerebro, "config_mgr", None) or ConfigManager()
            return cfg_mgr.obter_permissoes()

        @self.app.post("/api/sistema/permissoes")
        async def api_salvar_permissoes(dados: Dict[str, Any]):
            cfg_mgr = getattr(self.cerebro, "config_mgr", None) or ConfigManager()
            cfg_mgr.salvar_permissoes(dados)
            return {"sucesso": True, "permissoes": dados}

        @self.app.post("/api/sistema/executar-app")
        async def api_executar_app(dados: Dict[str, Any]):
            app_nome = dados.get("app", "")
            from ferramentas.sistema_linux import ferramentas_linux
            sucesso, msg, precisa_conf = ferramentas_linux.abrir_aplicativo(app_nome)
            return {"sucesso": sucesso, "mensagem": msg, "precisa_confirmacao": precisa_conf}

        @self.app.get("/api/sistema/diretorio")
        async def api_listar_diretorio(caminho: str = Query("~")):
            from ferramentas.sistema_linux import ferramentas_linux
            if self._caminho_tem_credenciais(caminho):
                raise HTTPException(status_code=404, detail="Diretório não disponível no explorador do HUD.")
            sucesso, resultado = ferramentas_linux.listar_diretorio(caminho)
            if sucesso:
                resultado = [item for item in resultado if not self._arquivo_sensivel(item["nome"])
                             and item["nome"] not in {".ssh", ".aws", ".gnupg"}]
            return {"sucesso": sucesso, "resultado": resultado}

        @self.app.get("/api/sistema/arquivo")
        async def api_ler_arquivo(caminho: str = Query(...)):
            arquivo = self._resolver_arquivo_usuario(caminho)
            if arquivo.stat().st_size > 1_000_000:
                raise HTTPException(status_code=413, detail="Arquivo maior que 1 MB não pode ser editado pelo HUD.")
            try:
                return {"caminho": str(arquivo), "conteudo": arquivo.read_text(encoding="utf-8")}
            except UnicodeDecodeError:
                raise HTTPException(status_code=415, detail="Arquivo binário não pode ser editado como texto.")

        @self.app.get("/api/sistema/arquivo/baixar")
        async def api_baixar_arquivo(caminho: str = Query(...)):
            arquivo = self._resolver_arquivo_usuario(caminho)
            return FileResponse(arquivo, filename=arquivo.name)

        @self.app.put("/api/sistema/arquivo")
        async def api_salvar_arquivo(dados: Dict[str, Any]):
            from ferramentas.sistema_linux import ferramentas_linux
            caminho = str(dados.get("caminho") or "")
            conteudo = dados.get("conteudo")
            if not isinstance(conteudo, str):
                raise HTTPException(status_code=400, detail="Conteúdo de texto inválido.")
            if len(conteudo.encode("utf-8")) > 1_000_000:
                raise HTTPException(status_code=413, detail="O arquivo excede o limite de 1 MB.")
            if dados.get("confirmado") is not True:
                raise HTTPException(status_code=409, detail="Confirmação explícita necessária para gravar alterações.")
            arquivo = self._resolver_arquivo_usuario(caminho, permitir_novo=True)
            sucesso, mensagem, precisa_confirmacao = ferramentas_linux.escrever_arquivo(
                str(arquivo), conteudo, confirmar_substituicao=True
            )
            if precisa_confirmacao:
                raise HTTPException(status_code=409, detail=mensagem)
            if not sucesso:
                raise HTTPException(status_code=400, detail=mensagem)
            return {"sucesso": True, "mensagem": mensagem}

        # --- API: Configurações Gerais ---
        @self.app.get("/api/configuracoes")
        async def api_obter_configuracoes():
            cfg_mgr = getattr(self.cerebro, "config_mgr", None) or ConfigManager()
            roteador = getattr(self.cerebro, "roteador_llm", None)
            return {
                "voz": cfg_mgr.obter_voz(),
                "modelos": cfg_mgr.obter_modelos(),
                "provedores": roteador.obter_status_provedores() if roteador else [],
                "interface": cfg_mgr.obter_interface(),
                "pesquisa": cfg_mgr.obter_pesquisa(),
                "personalidade": cfg_mgr.obter_personalidade(),
                "modo": cfg_mgr.obter_modo(),
            }

        @self.app.post("/api/configuracoes")
        async def api_salvar_configuracoes(dados: Dict[str, Any]):
            cfg_mgr = getattr(self.cerebro, "config_mgr", None) or ConfigManager()
            if "voz" in dados:
                cfg_mgr.salvar_voz(dados["voz"])
            if "modelos" in dados:
                cfg_mgr.salvar_modelos(dados["modelos"])
            if "interface" in dados:
                cfg_mgr.salvar_interface(dados["interface"])
                if "matiz_graus" in dados["interface"]:
                    barramento.publicar("cor", {"matiz_graus": dados["interface"]["matiz_graus"]})
            if "pesquisa" in dados:
                cfg_mgr.salvar_pesquisa(dados["pesquisa"])
            if "personalidade" in dados:
                cfg_mgr.salvar_personalidade(dados["personalidade"])
            if "modo" in dados:
                cfg_mgr.salvar_modo(dados["modo"])
            return {"sucesso": True}

        # --- API: Diagnósticos ---
        @self.app.post("/api/diagnosticos/microfone")
        async def api_diag_microfone():
            loop = asyncio.get_running_loop()
            def _testar():
                sessao = getattr(self.cerebro, "sessao_voz", None) or getattr(self.cerebro, "sessao", None)
                if not sessao:
                    from voz.sessao import SessaoVoz
                    sessao = SessaoVoz(cerebro=self.cerebro)
                return sessao.testar_microfone(segundos=2.0)
            return await loop.run_in_executor(None, _testar)

        @self.app.post("/api/diagnosticos/alto-falante")
        async def api_diag_falante():
            loop = asyncio.get_running_loop()
            def _testar():
                sessao = getattr(self.cerebro, "sessao_voz", None) or getattr(self.cerebro, "sessao", None)
                if not sessao:
                    from voz.sessao import SessaoVoz
                    sessao = SessaoVoz(cerebro=self.cerebro)
                return sessao.testar_alto_falante()
            return await loop.run_in_executor(None, _testar)

        @self.app.post("/api/diagnosticos/llm")
        async def api_diag_llm():
            loop = asyncio.get_running_loop()
            def _testar():
                roteador = getattr(self.cerebro, "roteador_llm", None)
                if roteador:
                    res = roteador.enviar_com_fallback("Teste de diagnóstico de latência e conexão.", "comando_simples")
                    return {
                        "sucesso": res.sucesso,
                        "provedor": res.provedor,
                        "modelo": res.modelo,
                        "resposta": res.conteudo,
                        "mensagem_erro": res.mensagem_erro,
                        "provedores": roteador.obter_status_provedores(),
                    }
                return {"sucesso": False, "mensagem_erro": "Roteador não inicializado."}
            return await loop.run_in_executor(None, _testar)

        # Servir arquivos estáticos (CSS, JS)
        if WEB_DIR.exists():
            self.app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @staticmethod
    def _arquivo_sensivel(nome: str) -> bool:
        nome = nome.lower()
        return (nome == ".env" or nome.startswith(".env.") or
                any(marca in nome for marca in ("secret", "senha", "password", "credential", "token")) or
                nome.endswith((".key", ".pem", ".p12", ".pfx")))

    @staticmethod
    def _caminho_tem_credenciais(caminho: str) -> bool:
        partes = Path(caminho).parts
        return any(p in {".ssh", ".aws", ".gnupg"} for p in partes)

    @classmethod
    def _resolver_arquivo_usuario(cls, caminho: str, permitir_novo: bool = False) -> Path:
        from ferramentas.sistema_linux import ferramentas_linux
        arquivo = ferramentas_linux.permissoes.resolver_caminho(caminho)
        if cls._arquivo_sensivel(arquivo.name) or cls._caminho_tem_credenciais(str(arquivo)):
            raise HTTPException(status_code=404, detail="Arquivo não disponível no explorador do HUD.")
        if not ferramentas_linux.permissoes.caminho_permitido(arquivo):
            raise HTTPException(status_code=403, detail="Caminho fora das pastas autorizadas.")
        if arquivo.exists() and not arquivo.is_file():
            raise HTTPException(status_code=400, detail="O caminho não é um arquivo.")
        if not arquivo.exists() and not permitir_novo:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
        return arquivo

    def _falar_resposta(self, texto: str, cancelamento: Optional[threading.Event] = None) -> None:
        """Fala a resposta do chat do HUD em segundo plano, sem travar a interface."""
        sintetizador = getattr(self.cerebro, "sintetizador", None)
        if sintetizador is None or not texto:
            return
        sessao_voz = getattr(self.cerebro, "sessao_voz", None)

        def falar_se_ativa() -> None:
            if cancelamento is not None and cancelamento.is_set():
                return
            if sessao_voz is not None:
                sessao_voz._tts_da_sessao_ativo = True
            try:
                sintetizador.falar_dinamico(
                    texto, bloqueante=True, cancelamento=cancelamento
                )
            finally:
                if sessao_voz is not None:
                    sessao_voz._tts_da_sessao_ativo = False

        threading.Thread(
            target=falar_se_ativa, daemon=True
        ).start()

    def _iniciar_requisicao(self, origem: str) -> tuple[threading.Event, bool]:
        iniciar = getattr(type(self.cerebro), "iniciar_requisicao", None)
        if callable(iniciar):
            token, anterior_cancelada = self.cerebro.iniciar_requisicao()
        else:
            with self._lock_requisicao_fallback:
                anterior = self._requisicao_fallback
                anterior_cancelada = bool(anterior and not anterior.is_set())
                if anterior_cancelada:
                    anterior.set()
                token = threading.Event()
                self._requisicao_fallback = token

        sintetizador = getattr(self.cerebro, "sintetizador", None)
        interromper = getattr(sintetizador, "interromper", None)
        fala_interrompida = bool(interromper and interromper(forcar=True) is True)
        if anterior_cancelada or fala_interrompida:
            barramento.publicar("interrompido", {
                "origem": origem,
                "requisicao": anterior_cancelada,
                "fala": fala_interrompida,
            })
            if fala_interrompida:
                barramento.publicar("nivel_voz_jarvis", 0.0)
            barramento.publicar("estado", "ouvindo")
        return token, callable(iniciar)

    def _finalizar_requisicao(self, token: threading.Event, central: bool) -> None:
        if central:
            self.cerebro.finalizar_requisicao(token)
        else:
            with self._lock_requisicao_fallback:
                if self._requisicao_fallback is token:
                    self._requisicao_fallback = None

    async def _processar_no_cerebro(
        self,
        texto: str,
        canal: str,
        cancelamento: Optional[threading.Event] = None,
        contexto_conversa: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Roda o cérebro (síncrono, pode demorar com LLM/internet) numa thread, sem travar o HUD."""
        loop = asyncio.get_running_loop()

        def processar() -> str:
            if cancelamento is not None and cancelamento.is_set():
                return ""
            metodo = self.cerebro.processar_texto
            try:
                parametros = inspect.signature(metodo).parameters
            except (TypeError, ValueError):
                parametros = {}
            argumentos: Dict[str, Any] = {"canal": canal}
            if "cancelamento" in parametros:
                argumentos["cancelamento"] = cancelamento
            if "contexto_conversa" in parametros:
                argumentos["contexto_conversa"] = contexto_conversa
            if argumentos.keys() != {"canal"}:
                return metodo(texto, **argumentos)
            return metodo(texto, canal=canal)

        return await loop.run_in_executor(None, processar)

    def _obter_contexto_conversa(
        self, limite: int = 12, conversa_id: Optional[int] = None
    ) -> List[Dict[str, str]]:
        if conversa_id is None:
            with self._lock_conversa:
                conversa_id = self._conversa_atual_id
        return self.memoria.obter_mensagens(conversa_id, limite=limite)

    def _gravar_mensagem_conversa(
        self, papel: str, texto: str, conversa_id: Optional[int] = None
    ) -> None:
        if conversa_id is None:
            with self._lock_conversa:
                conversa_id = self._conversa_atual_id
        self.memoria.adicionar_mensagem(conversa_id, papel, texto)

    async def _tratar_mensagem_cliente_seguro(self, msg: Dict[str, Any], websocket: WebSocket) -> None:
        try:
            await self._tratar_mensagem_cliente(msg, websocket)
        except Exception as e:
            print(f"[Jarvis] Erro ao tratar mensagem do HUD: {e}")
            barramento.publicar("mensagem", {
                "origem": "jarvis",
                "texto": "Tive um problema ao processar isso, senhor. Os detalhes estão no terminal.",
                "canal": "hud",
            })
            barramento.publicar("estado", "espera")

    async def _tratar_mensagem_cliente(self, msg: Dict[str, Any], websocket: WebSocket) -> None:
        tipo = msg.get("tipo")
        if tipo not in {"texto", "opcao_clicada", "cancelar"}:
            await self._tratar_mensagem_cliente_com_token(msg, websocket, None)
            return
        if tipo == "texto":
            texto = str(msg.get("dados") or "").strip()
            if not texto:
                return
            agora = time.monotonic()
            with self._lock_duplicata:
                # Deduplica retransmissões da mesma operação, não mensagens
                # intencionais que por acaso repetem o mesmo texto.
                request_id = msg.get("request_id")
                if isinstance(request_id, str) and 0 < len(request_id) <= 128:
                    self._requisicoes_recebidas = {
                        chave: ts for chave, ts in self._requisicoes_recebidas.items()
                        if agora - ts < 300.0
                    }
                    duplicada = request_id in self._requisicoes_recebidas
                    if not duplicada:
                        if len(self._requisicoes_recebidas) >= 2048:
                            mais_antiga = min(self._requisicoes_recebidas, key=self._requisicoes_recebidas.get)
                            self._requisicoes_recebidas.pop(mais_antiga, None)
                        self._requisicoes_recebidas[request_id] = agora
                else:
                    # Compatibilidade com clientes antigos sem ID idempotente.
                    duplicada = (
                        texto == self._ultima_mensagem_texto
                        and agora - self._ultima_mensagem_ts < 0.5
                    )
                    self._ultima_mensagem_texto = texto
                    self._ultima_mensagem_ts = agora
            if duplicada:
                return

        solicitacao = str(msg.get("dados") or "").strip()
        from core.execucoes import registro_execucoes
        inicio = time.perf_counter()
        try:
            execucao_id = registro_execucoes.iniciar(tipo, solicitacao, msg.get("request_id"))
        except Exception:
            execucao_id = None  # Falha do diário local não impede o chat.
        token: Optional[threading.Event] = None
        central = False
        resultado_execucao: Dict[str, str] = {}
        try:
            token, central = self._iniciar_requisicao("hud")
            handler = self._tratar_mensagem_cliente_com_token
            try:
                aceita_resultado = "resultado_execucao" in inspect.signature(handler).parameters
            except (TypeError, ValueError):
                aceita_resultado = True
            if aceita_resultado:
                await handler(msg, websocket, token, resultado_execucao)
            else:
                await handler(msg, websocket, token)
            estado = "cancelada" if token.is_set() else "concluida"
            resposta = resultado_execucao.get("resposta", "")
            if execucao_id:
                try:
                    registro_execucoes.finalizar(
                        execucao_id, estado, resposta=resposta,
                        duracao_ms=round((time.perf_counter() - inicio) * 1000, 2),
                    )
                except Exception:
                    pass
        except Exception as exc:
            if execucao_id:
                try:
                    if token is not None and token.is_set():
                        registro_execucoes.finalizar(execucao_id, "cancelada", duracao_ms=round((time.perf_counter() - inicio) * 1000, 2))
                    else:
                        registro_execucoes.finalizar(
                            execucao_id, "falhou", erro=f"{type(exc).__name__}: operação interrompida por erro.",
                            duracao_ms=round((time.perf_counter() - inicio) * 1000, 2),
                        )
                except Exception:
                    pass
            if token is None or not token.is_set():
                raise
        finally:
            if token is not None:
                self._finalizar_requisicao(token, central)

    async def _tratar_mensagem_cliente_com_token(
        self,
        msg: Dict[str, Any],
        websocket: WebSocket,
        cancelamento: Optional[threading.Event],
        resultado_execucao: Optional[Dict[str, str]] = None,
    ) -> None:
        """Processa requisições que chegam da interface pelo WebSocket."""
        tipo = msg.get("tipo")
        dados = msg.get("dados")

        if tipo == "modo_voz":
            sessao = getattr(self.cerebro, "sessao_voz", None)
            if sessao is None:
                if self.cerebro is None:
                    barramento.publicar("modo_voz", {"conversa_continua": False})
                    barramento.publicar("mensagem", {
                        "origem": "jarvis", "texto": "Não há um núcleo de voz iniciado nesta sessão.", "canal": "hud",
                    })
                    return
                try:
                    from voz.sessao import SessaoVoz
                    sessao = SessaoVoz(cerebro=self.cerebro)
                except Exception as exc:
                    barramento.publicar("modo_voz", {"conversa_continua": False})
                    barramento.publicar("mensagem", {
                        "origem": "jarvis", "texto": f"Não consegui iniciar a sessão de voz ({type(exc).__name__}).", "canal": "hud",
                    })
                    return
            conversa_continua = bool((dados or {}).get("conversa_continua"))
            sessao.em_modo_conversa = conversa_continua
            definir_estado = getattr(sessao, "definir_estado", None)
            if callable(definir_estado):
                definir_estado("em conversa" if conversa_continua else "ouvindo")
            else:
                sessao.estado = "em conversa" if conversa_continua else "ouvindo"
            cfg_voz = sessao.config_mgr.obter_voz() or {}
            cfg_voz["modo_conversa_inicio"] = conversa_continua
            sessao.config_mgr.salvar_voz(cfg_voz)
            barramento.publicar("modo_voz", {"conversa_continua": conversa_continua})
            sessao._publicar_estado_captura()
            iniciar = getattr(sessao, "iniciar_em_background", None)
            if callable(iniciar):
                try:
                    parametros = inspect.signature(iniciar).parameters
                except (TypeError, ValueError):
                    parametros = {}
                if "saudar" in parametros:
                    iniciar(saudar=False)
                else:
                    iniciar()

        elif tipo == "texto":
            # Entrada de texto do chat do HUD -> envia para o pipeline do cérebro
            texto_usuario = str(dados or "").strip()
            if not texto_usuario:
                return
            with self._lock_conversa:
                conversa_id = self._conversa_atual_id

            # Publica evento de mensagem do usuário
            if cancelamento is not None and cancelamento.is_set():
                return
            barramento.publicar("mensagem", {"origem": "usuario", "texto": texto_usuario, "canal": "hud"})
            contexto_conversa = self._obter_contexto_conversa(conversa_id=conversa_id)
            self._gravar_mensagem_conversa("usuario", texto_usuario, conversa_id)

            # Executa no cérebro
            resposta = ""
            if self.cerebro:
                resposta = await self._processar_no_cerebro(
                    texto_usuario, "hud_chat", cancelamento, contexto_conversa
                )
            elif self.despachante_mensagem:
                resposta = self.despachante_mensagem(texto_usuario)
            else:
                resposta = "Comando recebido pela interface HUD, senhor."

            if cancelamento is not None and cancelamento.is_set():
                return
            if resultado_execucao is not None:
                resultado_execucao["resposta"] = resposta
            self._gravar_mensagem_conversa("assistente", resposta, conversa_id)
            barramento.publicar("mensagem", {"origem": "jarvis", "texto": resposta, "canal": "hud"})
            self._falar_resposta(resposta, cancelamento)

        elif tipo == "opcao_clicada":
            # Usuário clicou em uma opção no painel do modo consultivo
            escolha = str(dados or "").strip()
            if cancelamento is not None and cancelamento.is_set():
                return
            with self._lock_conversa:
                conversa_id = self._conversa_atual_id
            mensagem_usuario = f"Opção selecionada: {escolha}"
            contexto_conversa = self._obter_contexto_conversa(conversa_id=conversa_id)
            self._gravar_mensagem_conversa("usuario", mensagem_usuario, conversa_id)
            barramento.publicar("mensagem", {"origem": "usuario", "texto": mensagem_usuario, "canal": "hud"})
            if self.cerebro:
                resp = await self._processar_no_cerebro(
                    escolha, "hud_click", cancelamento, contexto_conversa
                )
                if cancelamento is not None and cancelamento.is_set():
                    return
                if resultado_execucao is not None:
                    resultado_execucao["resposta"] = resp
                self._gravar_mensagem_conversa("assistente", resp, conversa_id)
                barramento.publicar("mensagem", {"origem": "jarvis", "texto": resp, "canal": "hud"})
                self._falar_resposta(resp, cancelamento)

        elif tipo == "cancelar":
            # Botão 'cancelar tudo'
            if cancelamento is not None and cancelamento.is_set():
                return
            with self._lock_conversa:
                conversa_id = self._conversa_atual_id
            mensagem_usuario = "Cancelar tudo"
            contexto_conversa = self._obter_contexto_conversa(conversa_id=conversa_id)
            self._gravar_mensagem_conversa("usuario", mensagem_usuario, conversa_id)
            barramento.publicar("mensagem", {"origem": "usuario", "texto": mensagem_usuario, "canal": "hud"})
            if self.cerebro:
                resp = await self._processar_no_cerebro(
                    "cancela tudo", "hud_click", cancelamento, contexto_conversa
                )
                if cancelamento is not None and cancelamento.is_set():
                    return
                if resultado_execucao is not None:
                    resultado_execucao["resposta"] = resp
                self._gravar_mensagem_conversa("assistente", resp, conversa_id)
                barramento.publicar("mensagem", {"origem": "jarvis", "texto": resp, "canal": "hud"})
                self._falar_resposta(resp, cancelamento)

        elif tipo == "comando_janela":
            # Comando de controle da janela (minimizar, alternar modo, fechar)
            barramento.publicar("janela", dados)
            # Pausa/retoma coleta de métricas de sistema conforme visibilidade
            if isinstance(dados, dict):
                acao = dados.get("acao", "")
                if acao in ("ocultar", "minimizar"):
                    self._pausar_metricas = True
                elif acao in ("mostrar", "restaurar"):
                    self._pausar_metricas = False

    def iniciar_transmissao_eventos(self, loop: asyncio.AbstractEventLoop) -> None:
        """Conecta o barramento de eventos síncrono ao loop assíncrono do WebSocket."""
        self._loop_eventos = loop

        def on_evento(tipo: str, dados: Any):
            if not self.conexoes_ativas or not self._loop_eventos:
                return
            payload = json.dumps({"tipo": tipo, "dados": dados}, ensure_ascii=False)
            # Agenda envio para todos os websockets ativos
            for ws in list(self.conexoes_ativas):
                asyncio.run_coroutine_threadsafe(self._enviar_ws_seguro(ws, payload), self._loop_eventos)

        self._desinscrever_bus = barramento.inscrever(on_evento)

        # Inicia coleta periódica de métricas de sistema (CPU / RAM)
        asyncio.run_coroutine_threadsafe(self._loop_metricas_sistema(), loop)

    async def _loop_metricas_sistema(self) -> None:
        """Coleta CPU e RAM a cada 2.5 segundos e publica no barramento.
        Pausa quando a janela está oculta (_pausar_metricas=True).
        Força GC se o processo ultrapassar ~280 MB de RAM."""
        try:
            import gc
            import resource
            import psutil
            while True:
                if not self._pausar_metricas:
                    cpu = psutil.cpu_percent(interval=None)
                    ram = psutil.virtual_memory().percent
                    barramento.publicar("sistema", {"cpu_percent": cpu, "ram_percent": ram})

                    # Watchdog de RAM do processo Python (~300 MB)
                    try:
                        ram_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
                        if ram_mb > 280:
                            gc.collect()
                            barramento.publicar("alerta", {"tipo": "ram_alta", "mb": round(ram_mb)})
                    except Exception:
                        pass

                await asyncio.sleep(2.5)
        except Exception:
            pass

    async def _enviar_ws_seguro(self, ws: WebSocket, payload: str) -> None:
        try:
            await ws.send_text(payload)
        except Exception:
            self.conexoes_ativas.discard(ws)

    def parar(self):
        if self._desinscrever_bus:
            self._desinscrever_bus()
            self._desinscrever_bus = None
