"""
core/agente.py - Agente de Execução do Jarvis com suporte aos Modos Direto e Consultivo,
confirmação de ações protegidas, controle de etapas e estimativa de tempo.
"""
from __future__ import annotations

import re
import inspect
import subprocess
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional
from pathlib import Path

from core.auditoria import auditoria
from core.classificador_modo import ClassificadorModo
from core.config_loader import ConfigManager
from ferramentas.basicas import FerramentasBasicas
from ferramentas.sistema_linux import FerramentasLinux


def normalizar(texto: str) -> str:
    """minúsculas, sem acento e sem pontuação (\"Opção 2!\" -> \"opcao 2\")."""
    nfd = unicodedata.normalize("NFD", texto.lower())
    sem_acento = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", sem_acento)).strip()


# Só cancela se a frase INTEIRA for um pedido de parada. "para" solto dentro de
# "pesquise para mim" ou "preparar" não cancela nada.
_CANCELAR = re.compile(
    r"^(?:jarvis )?(?:para|pare|espera|espere|cancela|cancele|cancelar|aborta|aborte|abortar)"
    r"(?: (?:tudo|isso|agora|ai|por favor|a tarefa|a operacao|jarvis))*$"
)

# "pesquise X", "procure X na internet", "busque X", "pesquisar X"
_PESQUISA = re.compile(
    r"^(?:jarvis )?(?:por favor )?(?:pesquis\w*|procur\w*|busc\w*|busq\w*)\s+(?:(?:na|pela|no) (?:internet|web|google)\s+)?"
    r"(?:(?:por|sobre|a respeito de|para mim)\s+)?(?P<consulta>.+)$"
)
_PEDIDO_OPERACIONAL = re.compile(
    r"^(?:jarvis )?(?:(?:por favor|preciso que(?: voce)?|quero que|pode) )?"
    r"(?:crie|criar|organize|organizar|refatore|refatorar|apague|apagar|remova|remover|"
    r"delete|instale|instalar|execute|executar|valide|validar|verifique|verificar|rode|rodar|gere|gerar|escreva|escrever|modifique|"
    r"modificar|edite|editar|copie|copiar|mova|mover|limpe|limpar|configure|configurar)\b"
)
_CRIAR_ARQUIVO = re.compile(
    r"^(?:jarvis\s*,?\s*)?(?:crie|criar|escreva|escrever)\s+(?:um\s+)?arquivo\s+"
    r"(?P<caminho>.+?)\s+com\s+(?:o\s+)?conte[uú]do\s*[:=]\s*(?P<conteudo>[\s\S]+)$",
    re.IGNORECASE,
)
_EXECUTAR_TESTES = re.compile(
    r"^(?:jarvis\s*,?\s*)?(?:rode|rodar|execute|executar)\s+(?:os\s+)?testes\s+(?:de|do arquivo)\s+"
    r"(?P<caminho>tests/test_[A-Za-z0-9_]+\.py)$",
    re.IGNORECASE,
)
_VALIDAR_PROJETO = re.compile(
    r"^(?:jarvis )?(?:valide|validar|verifique|verificar|rode|rodar|execute|executar) "
    r"(?:(?:a|o) )?(?:projeto|validacao completa(?: do projeto)?|suite completa(?: de testes)?|todos os testes do projeto)$"
)


class AgenteExecucao:
    """Controla o fluxo de raciocínio, planejamento e execução de tarefas."""

    def __init__(
        self,
        config_mgr: Optional[ConfigManager] = None,
        classificador_modo: Optional[ClassificadorModo] = None,
        roteador_llm: Optional[Any] = None,
        ferramentas_linux: Optional[FerramentasLinux] = None,
        gerenciador_tarefas: Optional[Any] = None,
        relogio: Callable[[], float] = time.time,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self.classificador = classificador_modo or ClassificadorModo(self.config_mgr)
        self.roteador = roteador_llm
        self.ferramentas_linux = ferramentas_linux or FerramentasLinux(self.config_mgr)
        self.gerenciador_tarefas = gerenciador_tarefas
        self.relogio = relogio

        self.operacao_pendente: Optional[Dict[str, Any]] = None

    def obter_tratamento(self) -> str:
        return self.config_mgr.obter_personalidade().get("tratamento", "senhor")

    def _responder_roteador(
        self, mensagem: str, usuario: str, historico: Optional[List[Dict[str, str]]]
    ) -> str:
        responder = self.roteador.responder
        argumentos: Dict[str, Any] = {"usuario": usuario}
        if historico:
            try:
                parametros = inspect.signature(responder).parameters
                aceita_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parametros.values())
                if "historico" in parametros or aceita_kwargs:
                    argumentos["historico"] = historico
            except (TypeError, ValueError):
                pass
        return responder(mensagem, **argumentos)

    def executar(
        self,
        texto: str,
        usuario: str = "Felipe",
        historico: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Ponto de entrada do agente."""
        t = self.obter_tratamento()
        texto_norm = texto.lower().strip()

        # 0. Interrupção / Cancelamento
        if _CANCELAR.match(normalizar(texto)):
            from core.eventos import barramento
            barramento.publicar("opcoes", None)
            barramento.publicar("tarefa", None)
            barramento.publicar("estado", "espera")
            if self.operacao_pendente:
                if self.operacao_pendente and self.operacao_pendente.get("tipo") in {"executar_testes", "validar_projeto"}:
                    try:
                        self._obter_gerenciador_tarefas().cancelar(self.operacao_pendente["tarefa_id"])
                    except Exception:
                        pass
                self.operacao_pendente = None
                auditoria.registrar("tarefa_cancelada", {"texto": texto}, usuario=usuario)
                return f"Tarefa interrompida e cancelada, {t}. Nenhuma alteração pendente foi aplicada."
            return f"Operação interrompida, {t}."

        # 1. Mudança de modo por voz (ex: "modo consultivo sempre")
        res_cfg = self.classificador.processar_comando_configuracao(texto)
        if res_cfg:
            _, msg = res_cfg
            return msg

        if self.operacao_pendente:
            return self._tratar_confirmacao_operacao(texto, usuario)

        # 3. Classificar modo da tarefa (direto ou consultivo)
        modo = self.classificador.classificar(texto)

        if modo == "consultivo":
            return self._iniciar_fluxo_consultivo(texto, usuario)
        else:
            return self._executar_modo_direto(texto, usuario, historico)

    def _iniciar_fluxo_consultivo(self, texto: str, usuario: str) -> str:
        """Responde pedidos consultivos sem inventar plano ou progresso operacional."""
        resultado = self._executar_modo_direto(texto, usuario, None)
        verificado = self._resultado_local_verificado(texto, resultado)
        auditoria.registrar(
            "pedido_consultivo_resposta_direta", {"resultado_local_verificavel": verificado},
            usuario=usuario, sucesso=verificado,
        )
        if verificado:
            return resultado
        return (f"{resultado}\n\nEsta resposta não representa um plano persistente nem a execução de várias etapas. "
                "O pedido foi respondido sem marcar alterações como concluídas.")

    @staticmethod
    def _resultado_local_verificado(pedido: str, resultado: str) -> bool:
        """Reconhece somente resultados já confirmados pelas ferramentas locais existentes."""
        pedido_norm = normalizar(pedido)
        resultado_norm = normalizar(resultado)
        if any(termo in pedido_norm for termo in ("horas", "que dia", "data de hoje")):
            return resultado_norm.startswith("hoje e")
        if "lembrete" in pedido_norm:
            if any(termo in pedido_norm for termo in ("listar", "quais", "mostre")):
                return resultado_norm.startswith(("lembretes registrados", "nenhum lembrete"))
            return resultado_norm.startswith("lembrete salvo")
        return resultado_norm.startswith((
            "status do sistema verificado:", "diretorio consultado:", "arquivo gravado e verificado:"
        ))

    def _executar_ferramenta_local(self, texto: str, usuario: str) -> Optional[str]:
        """Executa capacidades locais allowlisted com confirmação e verificação real."""
        pedido = normalizar(texto)
        if _VALIDAR_PROJETO.fullmatch(pedido):
            try:
                tarefa = self._obter_gerenciador_tarefas().criar_validacao_projeto(usuario)
            except Exception as exc:
                return f"Não preparei a validação do projeto ({type(exc).__name__})."
            self.operacao_pendente = {
                "tipo": "validar_projeto", "tarefa_id": tarefa["id"],
                "criado_em": self.relogio(), "usuario": usuario,
            }
            return (
                "A validação completa do projeto está aguardando confirmação. "
                "Ela executará somente a suíte pytest, compilação Python, verificações de sintaxe JavaScript "
                "e conferência do diff. Ainda não iniciei. Responda 'sim, confirmo' ou 'cancelar'."
            )
        teste = _EXECUTAR_TESTES.match(texto.strip())
        if teste:
            raiz = Path(__file__).resolve().parent.parent
            destino_teste = (raiz / teste.group("caminho")).resolve()
            pasta_testes = (raiz / "tests").resolve()
            if destino_teste.parent != pasta_testes or not destino_teste.is_file():
                return "Não agendei os testes: informe um arquivo existente tests/test_*.py."
            try:
                tarefas = self._obter_gerenciador_tarefas()
                tarefa = tarefas.criar_tarefa_testes(destino_teste.name, usuario)
            except Exception as exc:
                return f"Não preparei a tarefa de testes ({type(exc).__name__})."
            self.operacao_pendente = {
                "tipo": "executar_testes", "caminho": teste.group("caminho"),
                "destino_resolvido": str(destino_teste), "tarefa_id": tarefa["id"],
                "criado_em": self.relogio(), "usuario": usuario,
            }
            return (f"A execução de {destino_teste.name} pode alterar arquivos temporários. "
                    "Ainda não iniciei os testes. Responda 'sim, confirmo' para executar ou 'cancelar'.")

        leitura = re.search(
            r"^(?:jarvis )?(?:leia|ler|mostre|mostrar|abra|abrir) (?:o )?(?:arquivo|conteudo do arquivo) (.+)$",
            texto.strip(), re.IGNORECASE,
        )
        if leitura:
            caminho = leitura.group(1).strip().strip("'\" ").rstrip(".,!? ")
            sucesso, conteudo = self.ferramentas_linux.ler_arquivo(caminho, usuario=usuario)
            if not sucesso:
                return f"Não consegui ler o arquivo: {conteudo}"
            return f"Arquivo lido e verificado ({caminho}):\n{conteudo}"

        comandos_dev = (
            (("verifique o estado do git", "estado do git", "git status do projeto"), ["git", "status", "--short", "--branch"], "Estado Git"),
            (("resuma o diff", "resumo do diff", "git diff stat"), ["git", "diff", "--stat"], "Resumo do diff"),
            (("verifique o diff", "git diff check", "verifique whitespace do diff"), ["git", "diff", "--check"], "Verificação do diff"),
        )
        for frases, argv, rotulo in comandos_dev:
            if any(frase in pedido for frase in frases):
                try:
                    resultado = subprocess.run(
                        argv, cwd=str(Path(__file__).resolve().parent.parent),
                        capture_output=True, text=True, timeout=15, check=False,
                    )
                except (OSError, subprocess.TimeoutExpired) as exc:
                    return f"{rotulo} não executado ({type(exc).__name__})."
                if resultado.returncode != 0:
                    return f"{rotulo} falhou (código {resultado.returncode})."
                saida = (resultado.stdout or "Sem alterações ou problemas encontrados.").strip()
                return f"{rotulo} executado (código 0):\n{saida[:12000]}"

        criar = _CRIAR_ARQUIVO.match(texto.strip())
        if criar:
            caminho = criar.group("caminho").strip().strip("'\" ").rstrip(".,!? ")
            conteudo = criar.group("conteudo")
            if len(conteudo.encode("utf-8")) > 1_000_000:
                return "Não criei o arquivo: o conteúdo excede o limite de 1 MB."
            try:
                destino = self.ferramentas_linux.permissoes.resolver_caminho(caminho)
                if not self.ferramentas_linux.permissoes.caminho_permitido(destino):
                    return "Não criei o arquivo: o destino está fora das pastas autorizadas."
                if self.ferramentas_linux._caminho_sensivel(destino):
                    return "Não criei o arquivo: destinos de credenciais ou chaves são bloqueados."
                nivel = self.ferramentas_linux.permissoes.nivel_operacao("escrita")
                if nivel == "bloqueado":
                    return "Não criei o arquivo: a política de escrita está bloqueada."
                self.operacao_pendente = {
                    "tipo": "gravar_arquivo", "caminho": caminho, "conteudo": conteudo,
                    "destino_resolvido": str(destino),
                    "criado_em": self.relogio(), "usuario": usuario,
                }
                from core.eventos import barramento
                barramento.publicar("tarefa", {
                    "nome": f"Gravar arquivo {destino.name}", "status": "aguardando_confirmacao",
                    "etapa_atual": 0, "total_etapas": 1, "progresso": 0,
                    "tempo_estimado": "aguardando confirmação", "tempo_decorrido": "0s",
                    "status_etapas": [{"descricao": f"Criar ou substituir {destino.name}", "status": "pendente"}],
                })
                return (f"A gravação de {destino.name} altera dados. Ainda não fiz alterações. "
                        "Responda 'sim, confirmo' para gravar ou 'cancelar'.")
            except Exception as exc:
                return f"Não criei o arquivo: validação falhou ({type(exc).__name__})."
            return self._gravar_arquivo_verificado(caminho, conteudo, usuario, confirmado=False)

        if any(termo in pedido for termo in (
            "status do sistema", "estado do sistema", "uso do sistema",
            "uso de memoria", "uso de cpu", "recursos do sistema",
        )):
            try:
                import json
                status = self.ferramentas_linux.obter_status_hardware()
                return "Status do sistema verificado: " + json.dumps(status, ensure_ascii=False)
            except Exception as exc:
                return f"Falha ao consultar o sistema: {type(exc).__name__}."

        intencao_lista = any(termo in pedido for termo in (
            "liste arquivos", "liste os arquivos", "listar arquivos", "listar os arquivos",
            "mostre arquivos", "mostre os arquivos", "liste itens",
            "mostrar conteudo da pasta", "liste o conteudo", "listar diretorio",
        ))
        if not intencao_lista:
            return None
        caminho = re.search(r"\b(?:pasta|diret[oó]rio)\s+(.+)$", texto, re.IGNORECASE)
        if caminho is None:
            caminho = re.search(r"\bem\s+((?:~|/)[^,;.!?]+)$", texto, re.IGNORECASE)
        if caminho is None:
            return "Informe o caminho da pasta para eu listar; nenhuma pasta foi acessada."
        destino = caminho.group(1).strip().strip("'\" ").rstrip(".,!? ")
        if destino.lower().startswith("chamada "):
            destino = destino[8:].strip()
        sucesso, itens = self.ferramentas_linux.listar_diretorio(destino, usuario=usuario)
        if not sucesso:
            return f"Não consegui listar a pasta: {itens}"
        linhas = [f"[{item['tipo']}] {item['nome']}" for item in itens]
        conteudo = "\n".join(linhas) if linhas else "A pasta está vazia."
        return f"Diretório consultado: {destino}; {len(itens)} item(ns).\n{conteudo}"

    def _tratar_confirmacao_operacao(self, texto: str, usuario: str) -> str:
        operacao = self.operacao_pendente
        if operacao is None:
            return "Não há operação aguardando confirmação."
        if self.relogio() - operacao["criado_em"] > 120:
            if operacao.get("tipo") in {"executar_testes", "validar_projeto"}:
                try:
                    self._obter_gerenciador_tarefas().cancelar(operacao["tarefa_id"])
                except Exception:
                    pass
            self.operacao_pendente = None
            from core.eventos import barramento
            barramento.publicar("tarefa", None)
            return "A confirmação expirou. Nenhuma ação foi executada."
        decisao = normalizar(texto)
        if decisao not in {"sim confirmo", "confirmo"}:
            if decisao in {"nao confirmo", "nao", "cancela", "cancelar"}:
                if operacao.get("tipo") in {"executar_testes", "validar_projeto"}:
                    try:
                        self._obter_gerenciador_tarefas().cancelar(operacao["tarefa_id"])
                    except Exception:
                        pass
                self.operacao_pendente = None
                from core.eventos import barramento
                barramento.publicar("tarefa", None)
                return "Operação cancelada. Nenhuma ação foi executada."
            return "Confirmação pendente. Diga exatamente 'sim, confirmo' ou 'cancelar'."
        if operacao.get("tipo") == "executar_testes":
            raiz = Path(__file__).resolve().parent.parent
            destino_teste = (raiz / operacao["caminho"]).resolve()
            if (str(destino_teste) != operacao["destino_resolvido"]
                    or destino_teste.parent != (raiz / "tests").resolve()
                    or not destino_teste.is_file()):
                self.operacao_pendente = None
                from core.eventos import barramento
                barramento.publicar("tarefa", None)
                return "Não executei os testes: o arquivo mudou ou deixou de ser válido."
            self.operacao_pendente = None
            return self._executar_testes_verificados(
                destino_teste, usuario or operacao["usuario"], operacao["tarefa_id"]
            )
        if operacao.get("tipo") == "validar_projeto":
            self.operacao_pendente = None
            return self._executar_validacao_projeto(operacao["tarefa_id"])
        try:
            destino_atual = self.ferramentas_linux.permissoes.resolver_caminho(operacao["caminho"])
            if (str(destino_atual) != operacao["destino_resolvido"]
                    or not self.ferramentas_linux.permissoes.caminho_permitido(destino_atual)
                    or self.ferramentas_linux._caminho_sensivel(destino_atual)):
                self.operacao_pendente = None
                from core.eventos import barramento
                barramento.publicar("tarefa", None)
                return "Não gravei o arquivo: o destino mudou ou deixou de ser autorizado."
            if destino_atual.exists() and not destino_atual.is_file():
                self.operacao_pendente = None
                from core.eventos import barramento
                barramento.publicar("tarefa", None)
                return "Não gravei o arquivo: o destino não é um arquivo regular."
        except Exception as exc:
            self.operacao_pendente = None
            from core.eventos import barramento
            barramento.publicar("tarefa", None)
            return f"Não gravei o arquivo: revalidação falhou ({type(exc).__name__})."
        self.operacao_pendente = None
        return self._gravar_arquivo_verificado(
            operacao["caminho"], operacao["conteudo"], usuario or operacao["usuario"], confirmado=True
        )

    def _obter_gerenciador_tarefas(self):
        if self.gerenciador_tarefas is None:
            from core.tarefas import tarefas_verificadas
            self.gerenciador_tarefas = tarefas_verificadas
        return self.gerenciador_tarefas

    def _executar_testes_verificados(
        self, caminho: Path, usuario: str, tarefa_id: Optional[str] = None
    ) -> str:
        from core.eventos import barramento
        tarefas = self._obter_gerenciador_tarefas()
        if tarefa_id is None:
            tarefa_id = tarefas.criar_tarefa_testes(caminho.name, usuario)["id"]
        try:
            tarefa = tarefas.confirmar(tarefa_id)
        except Exception as exc:
            try:
                atual = tarefas.obter(tarefa_id)
                if atual and atual["estado"] == "aguardando_confirmacao":
                    tarefas.cancelar(tarefa_id)
            except Exception:
                pass
            barramento.publicar("tarefa", None)
            return f"Não executei os testes de {caminho.name} ({type(exc).__name__})."
        resultado = tarefa["resultado"]
        etapas = tarefa["etapas"]
        resumo_pytest = next((e["resumo"] for e in etapas if e["acao"] == "pytest"), "sem resultado de pytest")
        resumo_diff = next((e["resumo"] for e in etapas if e["acao"] == "verificar_diff"), "diff não verificado")
        return (f"Tarefa {tarefa['estado']}: pytest de {caminho.name}: {resumo_pytest}; "
                f"verificação final: {resumo_diff}. ID {tarefa_id}.")

    def _executar_validacao_projeto(self, tarefa_id: str) -> str:
        from core.eventos import barramento
        tarefas = self._obter_gerenciador_tarefas()
        try:
            tarefa = tarefas.confirmar(tarefa_id)
        except Exception as exc:
            try:
                atual = tarefas.obter(tarefa_id)
                if atual and atual["estado"] == "aguardando_confirmacao":
                    tarefas.cancelar(tarefa_id)
            except Exception:
                pass
            barramento.publicar("tarefa", None)
            return f"Não executei a validação completa ({type(exc).__name__})."
        etapas = "; ".join(f"{e['acao']}: {e['resumo']}" for e in tarefa["etapas"])
        return f"Validação do projeto {tarefa['estado']}: {etapas}. ID {tarefa_id}."

    def _gravar_arquivo_verificado(
        self, caminho: str, conteudo: str, usuario: str, *, confirmado: bool
    ) -> str:
        from core.eventos import barramento
        barramento.publicar("tarefa", {
            "nome": f"Gravar arquivo {Path(caminho).name}", "status": "em_execucao",
            "etapa_atual": 1, "total_etapas": 1, "progresso": 50,
            "tempo_estimado": "verificação local", "tempo_decorrido": "0s",
            "status_etapas": [{"descricao": "Gravar e verificar conteúdo", "status": "em_andamento"}],
        })
        sucesso, mensagem, precisa_confirmacao = self.ferramentas_linux.escrever_arquivo(
            caminho, conteudo, usuario=usuario, confirmar_substituicao=confirmado
        )
        verificado = False
        if sucesso and not precisa_confirmacao:
            try:
                destino = self.ferramentas_linux.permissoes.resolver_caminho(caminho)
                verificado = destino.read_bytes() == conteudo.encode("utf-8")
            except OSError:
                verificado = False
        estado = "concluida" if verificado else "falhou"
        barramento.publicar("tarefa", {
            "nome": f"Gravar arquivo {Path(caminho).name}", "status": estado,
            "etapa_atual": 1 if verificado else 0, "total_etapas": 1,
            "progresso": 100 if verificado else 0,
            "tempo_estimado": "verificação local", "tempo_decorrido": "concluído" if verificado else "falhou",
            "status_etapas": [{"descricao": "Gravar e verificar conteúdo", "status": estado}],
        })
        auditoria.registrar("agente_gravacao_verificada" if verificado else "agente_gravacao_falhou",
                           {"caminho": caminho}, usuario=usuario, sucesso=verificado)
        if verificado:
            return f"Arquivo gravado e verificado: {caminho}. {mensagem}"
        if precisa_confirmacao:
            return f"Não gravei o arquivo: {mensagem}"
        return f"Não consegui confirmar a gravação: {mensagem}"

    def _pesquisar_e_resumir(
        self,
        consulta: str,
        texto_original: str,
        usuario: str,
        historico: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Busca na web e, se houver LLM, resume o resultado em até 2 frases."""
        t = self.obter_tratamento()
        from core.eventos import barramento
        barramento.publicar("estado", "pensando")
        pesquisador_web = None
        textos = []
        imagens_automaticas = False
        try:
            from concurrent.futures import ThreadPoolExecutor
            from core.pesquisa_web import pesquisador_web
            cfg_pesquisa = self.config_mgr.carregar_yaml("pesquisa.yaml", {})
            imagens_automaticas = cfg_pesquisa.get("exibir_imagens_automatico", True) or any(
                w in texto_original.lower() for w in ["foto", "imagem", "figura", "visual", "veja"]
            )
            with ThreadPoolExecutor(max_workers=2) as pool:
                futuro_textos = pool.submit(pesquisador_web.buscar_texto, consulta, 3)
                futuro_imagens = (
                    pool.submit(pesquisador_web.buscar_imagens, consulta, 4)
                    if imagens_automaticas else None
                )
                textos = futuro_textos.result()
                barramento.publicar("imagens_encontradas", {
                    "consulta": consulta, "textos": textos, "imagens": [], "total_imagens": 0,
                })
                imgs = futuro_imagens.result() if futuro_imagens else []
        except Exception:
            imgs = []
        resultado = "\n".join(
            f"- {item.get('titulo', 'Resultado')}: {item.get('snippet', '')} ({item.get('url', '')})"
            for item in textos
        )

        # Publica resultados verificáveis no painel visual lateral do HUD.
        try:
            if pesquisador_web is None:
                from core.pesquisa_web import pesquisador_web
            barramento.publicar("imagens_encontradas", {
                "consulta": consulta,
                "textos": textos,
                "imagens": imgs,
                "total_imagens": len(imgs),
            })
        except Exception:
            pass
        if not resultado:
            return (f"Não consegui obter resultados textuais da web para '{consulta}' agora, {t}. "
                    "Verifique a conexão com a internet. Exibi no painel as imagens que consegui recuperar.")
        if self.roteador:
            prompt = (
                f"Pedido do usuário: {texto_original}\n\n"
                f"Resultados de uma busca na web:\n{resultado}\n\n"
                "Responda em português, em no máximo 2 frases curtas, usando apenas os resultados "
                "acima. Se eles não responderem ao pedido, diga isso."
            )
            try:
                resumo = self._responder_roteador(prompt, usuario, historico)
                if "provedores de inteligencia" in normalizar(resumo):
                    return (
                        f"Encontrei resultados na internet sobre '{consulta}', {t}, mas não há "
                        f"uma API de linguagem disponível para resumir. Resultados encontrados:\n{resultado}"
                    )
                return resumo
            except Exception as e:
                print(f"[Jarvis] Resumo da busca falhou ({e}); devolvendo o resultado bruto.")
        return f"Encontrei isto sobre '{consulta}', {t}:\n{resultado}"

    def _executar_modo_direto(
        self,
        texto: str,
        usuario: str,
        historico: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Executa diretamente e responde em uma frase concisa."""
        t = self.obter_tratamento()
        texto_norm = texto.lower()

        # Pesquisa na web ("pesquise X", "procure X na internet", "busque X")
        m_pesquisa = _PESQUISA.match(normalizar(texto))
        if m_pesquisa:
            return self._pesquisar_e_resumir(
                m_pesquisa.group("consulta").strip(), texto, usuario, historico
            )

        resultado_local = self._executar_ferramenta_local(texto, usuario)
        if resultado_local is not None:
            return resultado_local

        # Consultas de data e hora
        if "horas" in texto_norm or "que dia" in texto_norm or "data de hoje" in texto_norm:
            return FerramentasBasicas.data_e_hora()

        # Lembretes
        if "lembrete" in texto_norm:
            if "listar" in texto_norm or "quais" in texto_norm:
                return FerramentasBasicas.listar_lembretes()
            # Salvar lembrete
            termo = texto_norm.replace("anotar lembrete", "").replace("lembrete", "").strip()
            return FerramentasBasicas.salvar_lembrete(termo or "Lembrete sem descrição")

        if _PEDIDO_OPERACIONAL.match(normalizar(texto)):
            return (
                f"Não executei essa ação, {t}: nenhuma ferramenta operacional autorizada atende "
                "esse pedido. Posso explicar alternativas; não vou afirmar que alterei o sistema."
            )

        # Se houver roteador LLM configurado, despacha para ele
        if self.roteador:
            return self._responder_roteador(texto, usuario, historico)

        return (
            f"Não executei essa solicitação, {t}: não há um provedor de linguagem nem uma ferramenta "
            "operacional compatível disponível. Nenhuma alteração foi feita."
        )
