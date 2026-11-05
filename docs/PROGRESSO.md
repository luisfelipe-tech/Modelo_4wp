# Progresso J.A.R.V.I.S.

## Atualização Mark VII — Etapa 16.1
- Incorporada à HUD real a identidade visual Mark VII completa do HTML fornecido: estados visuais conectados à orbe holográfica e aos indicadores, telemetria em tempo real (CPU, RAM, FPS medido), painéis holográficos flutuantes, visualização de pesquisa visual e síntese, controles e sequência de boot cinemática.
- O HTML de origem declarava o grafo e a memória como demonstrativos sem backend. Na HUD do projeto, essas telas continuam usando os dados persistidos e as APIs/WebSocket existentes; pesquisa, telemetria, permissões, voz e configurações permanecem conectadas aos recursos reais do Jarvis.
- Validação consolidada concluída:
  - Suíte integral pytest (`.venv/bin/python -X faulthandler -m pytest -q`): 270 aprovados, 0 falhas, código 0.
  - Verificação de sintaxe frontend: `node --check interface/web/app.js` e `node --check interface/web/orbe.js` aprovados.
  - Compilação dos módulos Python: `python3 -m compileall -q core interface main.py` aprovado.
  - Git diff formatting: `git diff --check` aprovado sem inconsistências.
  - Smoke test: servidor HUD iniciado em modo headless retornando 200 OK e servindo os novos componentes Mark VII.

## Correção da inicialização da HUD desktop
- Corrigido o travamento/ausência de resposta da janela GTK: `webview.start(gui="gtk")` agora roda na thread principal, conforme exigido pelo pywebview. O servidor Uvicorn atende em uma thread separada, inicia antes de abrir a HUD e encerra junto com a janela nativa; o fallback de navegador mantém o servidor até Ctrl+C.
- O log de inicialização não exibe mais o token de sessão; a interface recebe o token diretamente pela URL interna.
- Verificação: `tests/test_main.py` e `tests/test_janela.py` (7 aprovados); suíte integral `.venv/bin/python -X faulthandler -m pytest -q` (270 aprovados, 0 falhas, 0 não executados, código 0). A integração GTK pós-correção não foi repetida nesta fase; o teste confirma que a janela é aberta pela thread principal. A janela e áudio já tinham sido validados fisicamente no host na Fase 6.
- A porta padrão 8765 estava ocupada por um processo Python antes da reprodução; ele foi preservado. Portanto, a inicialização padrão não foi usada para iniciar uma segunda instância.

## Fase 3 — Recuperação segura do diário de execuções
- Na inicialização, registros deixados em `em_andamento` por encerramento abrupto são fechados como `interrompida`, com erro genérico e auditoria apenas da quantidade. O sistema não repete solicitações automaticamente, evitando duplicar ações potencialmente externas. O estado aparece na interface.
- Fluxo persistente e limitado de engenharia cobre executar um arquivo versionado `tests/test_*.py` e uma validação completa do projeto com cinco etapas fixas: suíte pytest, compileall, sintaxe de `app.js`, sintaxe de `orbe.js` e diff/Git. Cada etapa, revisão/hash do alvo, estado, contagens e horários são persistidos; conteúdo do chat e stdout bruto não são armazenados. Exige confirmação, pode ser cancelado ou pausado; retomada após pausa/reinício é explícita e começa no checkpoint verificado.
- A HUD oferece pausar, retomar e cancelar. No encerramento abrupto, tarefas ativas e confirmações pendentes viram `interrompida`; retomar requer ação explícita, revalida hash e estado Git. Escritas pendentes continuam sem replay após reinício porque seu conteúdo não é persistido.
- O modo consultivo genérico não exibe mais plano, opções, progresso ou conclusão de etapas que não executa. A resposta informa quando o pedido não teve execução multi-etapas.
- Objetivos arbitrários continuam sem executor genérico: o modelo não pode propor comandos nem gerar etapas executáveis. A persistência cobre somente os dois fluxos allowlisted descritos acima. Automações de diagnóstico existentes seguem pausáveis/reativáveis.
- Validação: `tests/test_execucoes.py` (5 aprovados), `tests/test_tarefas.py` e suítes relacionadas; fase de tarefas (80 aprovados), cobrindo cancelamento, pausa por checkpoint, retomada, hash alterado, reinício sem replay, permissão Git e API/HUD.

## Fase 5 — Dependências fixadas e adaptação do harness HTTP/WebSocket
- `instalar.sh` agora instala o lock `requirements-linux-py312.lock`, exportado do ambiente Linux x86_64/Python 3.12 validado, com 93 distribuições em versões exatas; PyTorch recebe o índice oficial CPU. `pip check` passou no ambiente atual e teste estrutural confirma que o lock está integrado ao instalador. O instalador não foi executado e nenhum pacote foi instalado nesta sessão.
- Validação reproduzível adicional: `pip install --dry-run --no-deps --no-index -r requirements-linux-py312.lock` passou para as 93 versões já instaladas, sem rede ou alterações; a instalação limpa real foi executada e registrada na fase abaixo.
- `Starlette TestClient` foi isolado contra ASGI puro e FastAPI mínimo. Em ambos, a chamada trava em `TestClient.handle_request` esperando `response_available`, enquanto o loop do portal permanece ocioso em `selectors.select`; por isso os quatro testes foram migrados para HTTPX `ASGITransport` assíncrono e harness WebSocket ASGI direto. `tests/test_interface_hud.py`: 20 aprovados.
- O caso de concorrência que travava foi ajustado para fechar explicitamente o loop de teste sem `asyncio.run()` aguardar o encerramento do executor padrão; passou sem exclusão.
- O executor de testes do chat usa ambiente mínimo, HOME/cache temporários e não herda credenciais do processo. O roteador também não abre explicitamente `.env` quando o marcador interno do executor está ativo; teste dedicado garante esse bloqueio.
- Revalidação integral após as fases de tarefa e extensão e o bloqueio de `.env`: 260 aprovados, 0 falhas e 0 testes omitidos (`.venv/bin/python -X faulthandler -m pytest -q`, código 0). Uma rodada focada anterior apresentou saída 139 após 87 aprovações e avisos ALSA; a mesma combinação repetida e as suítes completas terminaram com código 0. A causa do encerramento nativo intermitente não foi identificada.
- `pip check`, `bash -n instalar.sh`, `node --check` nos scripts da HUD, `compileall` e `git diff --check` passaram. A instalação limpa validou as dependências Python; dependências GTK/WebKit do sistema não foram instaladas.
- Smoke no HEAD `101d0fe`: HTTP 200 com token válido e 403 com token inválido; WebSocket autenticado entregou snapshot/histórico e pong. A tarefa completa foi confirmada pelo chat, respondeu após executar e ficou persistida como concluída.
- Smoke test do HEAD `a96f4f8`: servidor iniciado numa porta livre (35393); página com token válido 200 e inválido 403, status 200, WebSocket entregou snapshot/histórico e pong. Uma pergunta real de horário retornou resposta, persistiu exatamente duas mensagens e fechou a execução como `concluida`; conversa/execução temporárias foram removidas. A instância anterior na porta padrão não foi interrompida.
- No HEAD `658dc6a`, repetido o smoke HTTP/WebSocket/chat e validada a ferramenta de engenharia ponta a ponta: o pedido de testes ficou aguardando confirmação; após `sim, confirmo`, o arquivo allowlisted executou pytest, retornou contagem aprovada e diff limpo. As seis mensagens e três registros temporários foram conferidos e removidos. A instância final deste HEAD permanece ativa na porta 35393; a aplicação anterior não foi interrompida.

## Fase 4 — Limites de segurança das extensões
- O catálogo e dispatch continuam restritos a handlers registrados explicitamente no código; arquivos Python soltos não são importados nem executados. As permissões declaradas são verificadas no dispatch.
- Handlers Python internos continuam no mesmo processo e identidade Linux. Workers externos podem ser registrados explicitamente por caminho e executados via bubblewrap com ambiente limpo, UID 65534, namespaces de usuário/PID/IPC/UTS/rede, mounts somente leitura, `/tmp` privado e limites de CPU/memória/arquivos/tempo/saída. Código descoberto em disco nunca é importado nem executado automaticamente.
- Probe local: `bwrap --unshare-net` direto ainda falha ao configurar NETLINK_ROUTE. O launcher agora cria a rede sem rotas com `unshare --user --map-root-user --net` e executa bubblewrap dentro dela. Um worker real confirmou UID 65534, nenhuma interface IPv4, somente loopback IPv6 e ausência de visibilidade do checkout. A rede e o projeto permanecem inacessíveis ao worker; permissões lógicas continuam necessárias.
- Validação: `tests/test_extensoes.py` (8 aprovados), incluindo execução real isolada, protocolo JSON, usuário reduzido, mounts e interfaces de rede.

## Fase 2 — Leitura segura e verificações de engenharia allowlisted
- Leitura pelo chat agora usa a camada de permissões, bloqueia nomes/caminhos sensíveis, aceita somente UTF-8, limita cada arquivo a 1 MB/200 linhas e redige padrões comuns de credenciais no conteúdo; material PEM de chave privada não é exibido.
- Adicionados comandos de engenharia com argv fixo e diretório controlado: `git status --short --branch`, `git diff --stat`, `git diff --check`, um arquivo `tests/test_*.py` ou a validação completa predefinida. A validação exige confirmação, revalida arquivo/HEAD, tem timeout, confere Git e só informa contagens/estados; stdout bruto não é persistido nem enviado. Não há `shell=True`, interpolação de argumentos ou execução de texto arbitrário do usuário/modelo. Pedidos não allowlisted continuam recusados.
- Validação inicial: permissões/leitura (10 aprovados); agente (46 aprovados, 1 caso async de encerramento bloqueado). A revalidação posterior sem exclusões consta na fase de dependências. Testes cobrem limite e bloqueio de arquivo sensível, leitura de conteúdo real, argv allowlisted e recusa de comando shell arbitrário.

## Fase 1/2 — Proteção adicional de arquivos de credenciais
- O bloqueio inclui também `.gnupg`, `.kube`, arquivos de senha/keystore/wallet e formatos usuais de chaves. Leitores de texto removem padrões comuns de chaves, bearer tokens e atributos de senha/token antes de devolver conteúdo.
- Toda gravação agora exige confirmação explícita, inclusive criação de arquivo novo; o backend do HUD também recusa gravação sem o sinal de confirmação enviado após o diálogo do usuário.
- Validação final: as três suítes focadas (`tests/test_sistema_linux_e_permissoes.py`, `tests/test_agente_correcoes.py` e `tests/test_interface_hud.py`) somam 83 aprovados. A suíte integral atual soma 253 aprovados e inclui a confirmação da API HUD e a criação somente após confirmação no chat.

## Fase 6 — Disponibilidade de GUI e áudio neste ambiente
- Fora do sandbox, `xset q` conectou ao display `:0`; GTK 3 e WebKit2 4.1 estão instalados. O venv não inclui `gi` automaticamente, então `interface/janela.py` agora procura bindings GI da distribuição e os adiciona ao `sys.path` somente durante a abertura da janela.
- Janela real aberta pelo `GerenciadorJanela` com GTK/WebKit: documento carregado, `chatFeed` e `orbeCanvas` presentes e screenshot da própria janela capturado. A janela e a conversa de teste foram fechadas/removidas; configuração do usuário não foi alterada.
- `arecord -l` e `aplay -l` expõem HDA Intel PCH com entrada e saída analógicas. `sounddevice` capturou 5.600 amostras a 16 kHz durante 350 ms em memória (RMS 0,003015; pico 0,011408, sem salvar nem transcrever) e o `TocadorAudio` reproduziu um tom de baixa amplitude por 120 ms pelo dispositivo padrão.
- `python3 -m venv` do sistema ainda falha por falta de `python3.12-venv`; não instalei pacotes de sistema. As dependências Python foram validadas no venv limpo temporário descrito abaixo.

## Fase 3/5 — Validação de tarefas multi-etapas e instalação limpa
- Tarefa “valide o projeto” agora persiste um workflow fechado de cinco etapas e requer confirmação explícita; cancelamento e expiração atualizam o registro persistente, e retomada após reinício revalida o HEAD e continua do checkpoint. Comandos são argv fixos; workflows e etapas gerados livremente pelo modelo continuam recusados.
- Durante pytest disparado pelo chat, o processo filho usa banco SQLite temporário próprio. Isso impede que a importação do executor nos testes recupere ou altere o estado da tarefa que está executando a suíte.
- Instalei as 93 dependências exatas do lock em `/tmp/jarvis-limites-venv2` sem tocar no sistema nem no `.venv` do projeto. O ambiente foi criado sem pip pelo Python do projeto e recebeu os pacotes pelo `pip --python`; `pip check` aprovou. Suíte completa com ambiente limpo: 268 aprovados, 0 falhas, 0 omitidos. A criação padrão `python3 -m venv` não funciona nesta imagem sem `python3.12-venv`.
- Validação do executor: tarefas, agente e extensões (65 aprovados); `tests/test_janela.py` (5 aprovados); suíte completa no ambiente limpo (268 aprovados). Retomada em checkpoint, revalidação de HEAD, cancelamento, workflow fixo e isolamento real do worker cobertos.
- Smoke real do workflow no HEAD `101d0fe`: chat pediu confirmação, recebeu confirmação explícita e executou as cinco etapas; API/banco confirmaram estado `concluida`, 268 testes aprovados, zero falhas/omitidos e diff limpo. Conversa e relatórios temporários foram apagados; o registro de tarefa permanece. Tentativas iniciais falharam por Node ausente do PATH restrito e por asserções incompatíveis com esse PATH; a correção foi publicada e as falhas permaneceram auditáveis.

## Fase 1 — Escrita segura de arquivos pelo chat
- Fluxo de criação/sobrescrita finalizado com verificação de caminho autorizado, bloqueio de destinos com credenciais/chaves, limite de 1 MB e confirmação explícita antes de qualquer gravação; a política `bloqueado` continua impedindo a operação.
- Confirmações expiram em 120 segundos, podem ser canceladas e revalidam o caminho canônico, as permissões e o tipo do destino antes de gravar. A escrita é atômica; backups usam nomes exclusivos e nunca substituem cópias anteriores. O agente relê os bytes gravados antes de informar sucesso; auditoria não registra o conteúdo.
- Validação inicial: `tests/test_agente_correcoes.py` (44 aprovados, 1 caso de encerramento de executor bloqueado); a revalidação sem exclusões consta na fase de dependências. `tests/test_sistema_linux_e_permissoes.py` (9 aprovados). Cobertos criação, confirmação/cancelamento/expiração, alteração de caminho, política negada, credenciais, limite, backup anterior e falha de `os.replace` sem perda do original.
- Publicação e estado HTTP/WebSocket não foram verificados nesta fase: DNS para GitHub falhou e a inspeção da porta foi bloqueada pelo ambiente (`ss`: `Operation not permitted`). Não foi iniciada outra instância.

## Fechamento desta entrega — validação consolidada
- Suítes sem sobreposição: 215 testes aprovados; 5 casos foram deliberadamente excluídos/deselecionados por bloqueios ASGI/asyncio observados neste ambiente. Não houve falhas nos casos executados.
- Interface: 15 testes aprovados; quatro casos TestClient/ASGI não concluíram. Correções do agente: 31 aprovados; um caso com `asyncio.to_thread` não concluiu durante o encerramento do executor.
- `node --check` em `app.js` e `orbe.js`, `compileall` e `git diff --check` aprovados.
- Limites ainda pendentes de validação: captura/reprodução em hardware físico (nenhuma placa de som exposta), inspeção da janela WebKit/pywebview em desktop, execução de suíte ASGI completa em ambiente normal, OCR de documentos escaneados e rotinas autônomas genéricas/plugins dinâmicos.
- A execução de tarefas atualmente cobre diário de solicitações do chat e automações locais de diagnóstico somente leitura; isso não equivale a um agente genérico autorizado a executar qualquer objetivo ou comando.
- `config/interface.yaml` já estava modificado antes deste fechamento e foi preservado fora dos commits desta entrega.

## Revalidação integral e execução do checkout commitado
- `pytest -q --ignore=tests/test_interface_hud.py -k 'not test_servidor_roda_o_cerebro_fora_do_loop_de_eventos'`: 202 aprovados, nenhum erro de asserção.
- `tests/test_interface_hud.py` sem os quatro casos TestClient: 15 aprovados. Total combinado: 217 aprovados e 5 não executados por bloqueios do ambiente.
- Os quatro casos TestClient também travam com uma aplicação FastAPI mínima usando as versões presentes (FastAPI 0.162, Starlette 1.10 e httpx2 2.16). O caso restante trava no fechamento de `asyncio.run()` após `run_in_executor`; o faulthandler localizou a espera no encerramento do loop.
- Smoke test do processo principal: página autorizada 200, token inválido 403; APIs de grafo, conversas, documentos, execuções, automações, extensões e status do sistema retornaram 200. WebSocket real entregou snapshot e histórico, respondeu ping/pong e rejeitou token inválido.
- Teste ponta a ponta do chat pelo WebSocket: solicitação local de hora percorreu o cérebro, retornou resposta, persistiu exatamente as duas mensagens esperadas e registrou execução concluída. Conversa e relatório temporários foram removidos após a verificação.
- Encerramento corrigido: `main.py` para e aguarda a captura de voz, remove o assinante do barramento, cancela as tarefas assíncronas e fecha o loop. A sessão só interrompe o backend de áudio se houver reprodução ativa. Smoke test com voz ativa e Ctrl+C encerrou com código 0, sem double-free ou segfault.
- A instância desta revisão segue ativa em `http://127.0.0.1:18765/` (token efêmero no log local). A porta padrão 8765 já tinha uma sessão J.A.R.V.I.S. e não foi interrompida.
- A escuta em segundo plano inicializou, mas captura e reprodução físicas continuam sem validação: o ambiente não expõe dispositivos de áudio. O modo janela também não foi aberto: pywebview e navegadores não estão instalados neste ambiente.
- `node --check`, `compileall` e `git diff --check` aprovados. A configuração local previamente alterada permanece fora do commit.

## Fase 6 — Execução verificável de ferramentas locais
- O modo consultivo apresenta ferramentas compatíveis e deixa explícito que a opção de análise não executa nada. Respostas textuais do LLM não são tratadas como prova de alteração no sistema.
- Consultas reais locais agora incluem métricas de CPU/RAM/disco e listagem de diretórios usando a camada de permissões Linux; escrita, exclusão, comandos arbitrários e tarefas sem handler continuam sem execução automática.
- O agente só marca tarefas como concluídas quando uma capacidade local compatível retorna resultado verificável. Caso contrário, audita como não verificada e informa que não executou; uma resposta genérica sem provedor também não afirma “feito”.
- A HUD mostra estados planejada, em execução, concluída e não executada; descrições das etapas são inseridas como texto para impedir interpretação de HTML.
- Teste real após o commit: pelo chat WebSocket, listou `/home/felipe/Documentos/Javis` usando a permissão de diretório, persistiu a resposta e marcou a execução do pedido como processada. Um pedido por `/etc` foi negado sem conteúdo. Conversas e registros temporários foram removidos em ambos os casos.
- Validação: 209 testes aprovados e 1 caso async não executado; interface 16 aprovados e 4 TestClient não executados. Total: 225 aprovados, 5 não executados. Testes cobrem ferramenta real simulada por interface controlada, permissão negada, resultado local e estado visual. `node --check`, `compileall` e `git diff --check` aprovados.
- Pendência explícita: ainda não existe executor genérico de objetivos nem plano multi-etapas com operações de escrita. O núcleo recusa afirmar conclusão quando a ferramenta não existe.

## Fase 1 — Idempotência de mensagens do chat
- Interface atribui ID único aos envios e o servidor ignora somente retransmissões do mesmo ID por até cinco minutos.
- Mensagens com texto igual e IDs diferentes continuam sendo processadas; clientes antigos mantêm deduplicação temporal compatível.
- Cache de IDs é limitado a 2.048 entradas.
- Validação: `test_chat_web.py` (8 aprovados), `node --check` e `git diff --check` aprovados.

## Fase 2 — Navegação e recuperação de conversas
- HUD permite buscar por título ou conteúdo, criar, renomear, excluir e abrir conversas persistidas.
- A ativação restaura mensagens e sincroniza o identificador usado pela sessão de voz.
- Busca SQL usa parâmetros e restringe resultados a conversas e mensagens existentes.
- Validação: `test_chat_web.py` e `test_memoria_persistente.py` (20 aprovados), teste estrutural do HUD (1 aprovado), `node --check`, `compileall` e `git diff --check` aprovados. A seleção ampla que incluía testes ASGI conhecidos travou e foi interrompida.

## Fase 5 — Seleção e roteamento de provedores/modelos
- HUD permite modo automático ou seleção manual de provedor e modelo configurados, com fallback automático opcional.
- Credenciais não são enviadas para a interface; a lista só habilita APIs com chave configurada e o Ollama cadastrado localmente.
- Rota `somente_local` mantém prioridade sobre seleção manual; telemetria identifica modo, categoria e motivo operacional do roteamento.
- Validação: `test_roteador_modelos.py` (10 aprovados), teste estrutural do seletor HUD (1 aprovado), `node --check`, `compileall` e `git diff --check` aprovados. Suíte combinada da interface travou em teste ASGI e foi interrompida.

## Fase 7 — Alternância de tela cheia e restauração
- Transições entre tela cheia, compacto e widget agora atualizam a janela nativa, tamanho e estado sempre no topo sem alternar tela cheia duas vezes.
- Botão muda para RESTAURAR em tela cheia, retorna ao modo compacto e reflete comandos publicados pelo backend.
- Modos inválidos são recusados explicitamente.
- Validação: `test_janela.py` completo (4 aprovados), 2 testes focados de interface, `node --check`, `compileall` e `git diff --check` aprovados.

## Fase 5 — Observabilidade real das requisições de IA
- Painel recebe início, fallback, sucesso e falha de cada tentativa, com provedor/modelo e latência medida.
- Tokens da última resposta aparecem somente quando o provedor informa uso; contadores ausentes ficam identificados como não informados.
- Snapshot inicial não declara modelo nem métricas de CPU/RAM fictícias; campos aguardam a primeira medição real.
- Validação: `test_roteador_modelos.py` e `test_eventos.py` (16 aprovados), teste estrutural do painel (1 aprovado), `node --check`, `compileall` e `git diff --check` aprovados.

## Fase 4 — Edição rastreável do grafo de conhecimento
- SQLite ativa chaves estrangeiras, registra alterações de nós/relações e mantém histórico anterior/posterior.
- Backend permite editar nós e relações, cria relações só entre nós existentes e remove arestas em cascata ao excluir nós.
- HUD exibe atributos com inserção DOM segura, permite criar/editar/excluir pontos e relações com confirmação e consultar histórico.
- Pontos reais agora ocupam uma esfera de Fibonacci projetada em 3D com rotação; animação cai de 30 para 10 FPS acima de 70% de CPU e respeita redução de movimento.
- Validação: `test_grafo_conhecimento.py` completo (5 aprovados), testes de rota/estrutura HUD (2 aprovados; esfera animada novamente validada), `node --check`, `compileall` e `git diff --check` aprovados.

## Fase 3/5 — Base documental local e recuperação com fontes
- Adicionado índice SQLite local para documentos autorizados em texto, Markdown, CSV, JSON, Python, YAML, HTML, PDF, DOCX e ODT, com limite de 10 MB, atualização por arquivo e hash SHA-256. PDF usa `pdftotext` quando presente; documentos escaneados sem camada de texto não têm OCR.
- API valida cada caminho pelas permissões já aplicadas ao explorador, indexa fora do loop assíncrono, lista, pesquisa trechos com referências de origem e remove o índice sem apagar o arquivo original.
- Aba Pesquisa permite indexar, buscar e remover documentos locais; resultados são inseridos como texto seguro no DOM. Documentos indexados viram pontos reais no grafo e trechos relevantes são enviados ao roteador com instrução explícita para citar a fonte e tratar conteúdo como não confiável.
- Recuperação local usa busca textual SQLite, sem carregar modelo de embeddings nem fazer chamadas web.
- Validação: `test_base_conhecimento.py`, `test_roteador_modelos.py` e `test_grafo_conhecimento.py` (19 aprovados); 2 testes focados de API/UI documental aprovados; `node --check`, `compileall` e `git diff --check` aprovados. A execução integral de `test_interface_hud.py` travou ao iniciar um caso TestClient/ASGI neste ambiente, após os testes de roteador e grafo terem passado; testes documentais da mesma suíte passaram quando executados isoladamente.

## Fase 7 — Atalho de aplicativo para Linux Mint
- Adicionado ícone vetorial SVG da orbe e instalador de atalho `.desktop` para o menu do usuário, apontando ao ambiente virtual e ao `main.py` deste checkout.
- Instalação do atalho não requer sudo nem altera arquivos do sistema; o script pode ser executado depois da instalação do ambiente Python.
- Validação: `test_atalho_desktop.py` e `test_janela.py` (5 aprovados), execução isolada do instalador em diretório XDG temporário, `desktop-file-validate`, `bash -n`, `node --check`, `compileall` e `git diff --check` aprovados. O atalho está registrado em `~/.local/share/applications/jarvis.desktop` e o ícone em `~/.local/share/icons/hicolor/scalable/apps/jarvis.svg`.

## Fase 6/18 — Diário de execuções e relatórios do chat
- Cada entrada de chat recebe um registro SQLite separado da memória pessoal, com solicitação, resposta daquela execução, estado de processamento, duração e falha genérica sem stack trace ou conteúdo interno.
- Relatórios podem ser consultados, copiados, salvos como TXT e removidos na aba Sistema. A interface informa que o processamento concluído não garante que uma ação externa tenha sido verificada.
- O arquivo SQLite usa modo 0600, limita histórico a 5.000 registros e redige padrões comuns de chaves, bearer tokens e credenciais. Erro de gravação no diário não bloqueia o chat.
- Validação: `test_execucoes.py` e `test_chat_web.py` (13 aprovados); `node --check`, `compileall` e `git diff --check` aprovados.

## Fase 6/11 — Automações agendadas de diagnóstico
- Adicionado agendador persistente ativado junto ao ciclo de vida do servidor, com rotinas pausáveis, reativáveis, editáveis, executáveis agora e removíveis; execução simultânea da mesma rotina é impedida.
- Tipos disponíveis são somente leitura: espaço em disco, estado do serviço de usuário `jarvis.service` e modelos do endpoint local Ollama. Nenhum comando ou script arbitrário pode ser agendado.
- Cada execução grava estado, resultado, erro, duração e horário; a interface permite configurar intervalos de 1 minuto a 30 dias e consultar, copiar ou salvar o histórico.
- Validação: `test_automacoes.py`, `test_execucoes.py` e `test_chat_web.py` (18 aprovados); rotas CRUD e execução manual verificadas sem TestClient, execução agendada validada em thread de teste; `node --check`, `compileall` e `git diff --check` aprovados.

## Fase 5 — Privacidade local, roteamento adaptativo e custo informado
- Configuração da HUD permite forçar Ollama para chamadas ao modelo; nesse modo não há fallback remoto, e indisponibilidade local permanece explícita. Pesquisas web que o usuário pedir continuam dependendo da internet.
- Tarefas simples podem reordenar provedores após ao menos 3 medições de latência bem-sucedidas da sessão. Tarefas de código e raciocínio conservam a prioridade configurada. Eventos indicam a razão operacional e a mediana observada.
- Requisições OpenRouter pedem o campo de uso oficial e contabilizam somente `usage.cost` realmente retornado. O painel distingue custo da última chamada, da sessão e do dia; provedores que não informam custo aparecem como indisponíveis, sem estimativa baseada em preços memorizados.
- Validação: testes de privacidade local, latência adaptativa, custo OpenRouter, roteamento manual e eventos (19 aprovados); 2 testes focados de HUD, `node --check`, `compileall` e `git diff --check` aprovados.

## Fase 3 — Extração local de formatos documentais adicionais
- HTML/HTM remove conteúdo de script/estilo; DOCX e ODT são extraídos via XML da biblioteca padrão; PDF usa `pdftotext` local com limite de 100 páginas e 20 segundos, sem enviar documentos à web.
- Formatos inválidos, arquivos vazios, conteúdo extraído acima de 10 MB e PDF sem utilitário disponível retornam erro explícito. OCR não é simulado.
- Validação: `test_base_conhecimento.py` completo (5 aprovados), incluindo extração de um PDF real com o `pdftotext` instalado, além de HTML, DOCX e ODT; `compileall` e `git diff --check` aprovados.

## Fase 4/14 — Grafo WebGL leve e FPS medido
- Pontos reais do SQLite agora são enviados a um shader WebGL de pontos luminosos com profundidade; linhas, rótulos, foco e interação acessível permanecem na camada SVG.
- HUD identifica WebGL ou fallback SVG, mede FPS real por janela de um segundo, respeita alvo configurado de 30/60 FPS, redução automática sob CPU alta/FPS baixo e restauração de contexto perdido.
- Canvas usa resolução DPR limitada a 1,5, buffers reutilizados e `powerPreference=low-power`; nenhum framework ou CDN externo foi adicionado.
- Validação: testes focados do grafo/WebGL e HUD (3 aprovados), `node --check` e `git diff --check` aprovados. Renderização física em WebKit/pywebview ainda depende de inspeção em desktop.

## Fase 17 — Registro e inspeção de extensões confiáveis
- Registro tipado aceita extensões declaradas pelo código do projeto, exige correspondência exata entre ferramentas declaradas e handlers, valida permissões/dependências/configurações/testes e bloqueia dispatch sem permissões concedidas.
- Catálogo real lista extensões locais para base documental, automações, grafo e áudio; HUD mostra estado, dependências ausentes, ferramentas, permissões e arquivos de teste.
- Arquivos Python encontrados em disco nunca são importados automaticamente. Ativação/instalação dinâmica de plugins de terceiros continua desabilitada; um integrador precisa registrar o módulo por código e passar pelo modelo de permissões.
- Validação: `test_extensoes.py` completo (3 aprovados), `node --check`, `compileall` e `git diff --check` aprovados.

## Fase — Confiabilidade das respostas do assistente
- Prompt agora separa fatos, inferências e incertezas e evita alegar ações concluídas sem retorno de sucesso.
- Instruções de áudio refletem o estado real do microfone e tratam a entrada como transcrição STT, sem inventar análise acústica.
- Respostas complexas recebem estrutura de diagnóstico, plano, execução e resultado; pedidos simples permanecem diretos.
- Validação: `test_roteador_modelos.py` e `test_audio_diagnosticos_e_correcoes.py` (12 aprovados).

## Fase — Escuta de ativação com menor consumo em espera
- App inicia aguardando a palavra de ativação em vez de transcrever continuamente a conversa ambiente.
- Modo conversa continua disponível pelo botão e após ativação de voz; a sessão de voz já é iniciada em background pelo desktop.
- Whisper permanece sob demanda e só é chamado quando o áudio passa pelo limiar de energia.
- Validação: `test_sessao_voz.py` completo (20 aprovados).

## Fase — HUD futurista, orbe e profundidade do grafo
- HUD ganha camadas translúcidas, brilho e movimento em controles, respeitando `prefers-reduced-motion`.
- Orbe adiciona halos sutis às partículas próximas e corrige a transformação do canvas ao redimensionar em telas de alta densidade.
- Grafo usa projeção pseudo-3D estável com escala e opacidade por profundidade, sem alterar seus nós e relações reais.
- Validação: 2 testes focados de interface aprovados; `node --check` em `app.js` e `orbe.js` e `git diff --check` aprovados. A suíte ampliada da interface travou em teste com TestClient.

## Fase — Botão CONVERSA e escuta contínua acionável
- Botão recebe confirmação visual imediata pelo evento do servidor, fica vermelho em escuta contínua e retorna ao estilo normal ao desligar.
- O servidor garante a criação e inicialização em background da sessão quando o modo é ativado; não repete saudação ao iniciar a sessão pelo HUD.
- Alternâncias sucessivas não iniciam loops duplicados; desligar durante captura descarta o trecho parcial e retorna ao modo normal de wake word.
- Validação nesta sessão: `test_sessao_voz.py` (19 aprovados), dois testes focados de `test_interface_hud.py` aprovados, `node --check`, `compileall` e `git diff --check` aprovados. A suíte completa da interface travou em teste com TestClient e não foi concluída.
- Microfone físico não pôde ser validado neste ambiente, que não expõe placas de som.

## Fase — Pesquisa web funcional e especificações extensas de software
- Pesquisa textual usa parser HTML para recuperar título, trecho e URL de destino, incluindo normalização de links de redirecionamento do DuckDuckGo.
- Agente não dispara uma segunda requisição redundante quando a busca web não retorna resultados; avisa claramente quando não conseguiu obter fontes.
- Especificações com pelo menos 80 palavras ou 900 caracteres e termos de desenvolvimento seguem pelo modo direto automático; o roteador reserva até 2.200 tokens de saída e prazos maiores (90 s API, 240 s Ollama).
- Validação: suíte completa com 179 testes aprovados; busca real ao DuckDuckGo retornou dois resultados com URLs válidas. `compileall`, `node --check` e `git diff --check` aprovados.
- Correção de regressão detectada ao vivo: parser não chama `close()` dentro do callback do HTMLParser, evitando recursão ao atingir o limite de resultados.

## Fase — Comunicação por voz, modelo local e consumo diário
- HUD exibe o estado do microfone e sinaliza falhas de captura na etiqueta MIC IN; o estado faz parte do snapshot e é atualizado na captura.
- O HUD recebe o total diário real ao conectar e após cada resposta concluída, incluindo fallback Ollama.
- Ollama local usa Qwen3 1.7B (`qwen3:1.7b`), com contexto de 40.960 tokens pela API nativa e contagens devolvidas pelo Ollama.
- Ollama foi instalado e `qwen3:1.7b` baixado (aprox. 1,4 GB); roteador do JARVIS produziu uma resposta real usando o modelo. O modelo foi descarregado da RAM após o teste para liberar memória.
- Validação: suíte completa com 179 testes aprovados; `node --check`, `compileall` e `git diff --check` aprovados.
- Captura física do microfone e reprodução real não foram validadas neste ambiente, que não expõe placas de som (`arecord -l`: nenhuma placa encontrada).

## Fase — HUD interativa, voz contínua e arquivos locais
- Pesquisa de voz/chat publica textos e imagens reais no painel lateral; as consultas de texto e imagem rodam em paralelo e o painel exibe primeiro os textos.
- Galeria da aba Pesquisa abre imagens ampliadas com fonte externa validada; miniaturas e links são inseridos como nós DOM seguros.
- O controle CONVERSA ativa/desativa o ciclo contínuo de escuta sem exigir wake word; a sessão também sincroniza o controle quando a conversa começa ou termina por voz.
- Explorador nas pastas autorizadas permite abrir, editar e baixar arquivos; gravação exige confirmação, cria `.bak`, limita o editor a 1 MB e oculta caminhos comuns de credenciais.
- A HUD ganha prévia lateral de resultados e arquivos, feedback visual por estado, modais interativos e ajustes para telas menores.
- O painel MIC IN diferencia dispositivo ativo de STT indisponível; o consumo diário segue a data local do sistema.
- Validação: suíte completa com 179 testes aprovados, incluindo TestClient/ASGI; `node --check`, `compileall` e `git diff --check` aprovados.
- Renderização visual em janela e captura física de áudio permanecem sem validação manual neste ambiente headless, sem dispositivos de áudio.

## Fase 1, latência do áudio instantâneo (642144d): concluído
- `TocadorAudio` mantém WAVs em cache e inicia reprodução sem esperar por padrão.
- A sessão de voz solicita reprodução bloqueante para evitar captar o próprio áudio.
- Teste de latência mede o momento de chamada a `sounddevice.play` com áudio mockado.
- Cobertura inclui cache, reprodução sem espera e modo bloqueante.

## Fase 1, instrumentação de latência (958ff1e): concluído
- Evento `latencia` cobre captura finalizada, STT, cérebro e início de TTS, em milissegundos.
- O marcador de fim de fala vem da detecção real do silêncio configurado.
- STT e TTS medem suas etapas com `time.perf_counter()`.
- O painel Sistema não tem área apropriada para latência; HUD não foi alterada.

## Validação (terminal normal)
- Suíte completa: 147 aprovados, 0 falhas, 3 rodadas seguidas.

## Fase 1 — Interrupção da fala e cancelamento
- TTS pode ser interrompido por voz detectada durante reprodução ou por nova entrada do HUD.
- O tocador para `sounddevice` e encerra o processo externo ativo; a síntese Piper em biblioteca invalida a geração antes de reproduzir.
- O áudio bloqueante “Sim, senhor” fica protegido contra interrupção pelo microfone.
- Requisições compartilham token de cancelamento; respostas invalidadas não seguem para TTS nem para o chat.
- O barramento publica eventos `interrompido` com origem e etapas canceladas.
- Testes focados: 24 aprovados, 0 falhas; suíte completa e testes de bloqueio conhecidos não executados.

## Validação do Lote A (terminal normal)
- Suíte completa: 155 aprovados, 0 falhas, 3 rodadas seguidas, sem erro de PortAudio.
- Ajustes pós-Codex: fixture `_sem_audio_real` em tests/test_sessao_voz.py; asserções de test_piper_tts e test_integracao_completa atualizadas ao novo TTS.
- Pendente: estados reais (ouvindo/falando) e teste de servidor "resposta antiga não aparece depois da nova".

## Fase 1 — Lote B: HUD e estados reais
- Servidor ignora texto idêntico recebido dentro de 500 ms; testes de resposta antiga usam asyncio.Event sem threads de trabalho.
- Cada mensagem do HUD ganhou botão de cópia via Clipboard API com feedback temporário.
- Painel Sistema mostra as etapas e durações reais do evento `latencia`.
- Estado `ouvindo` depende da captura ativa; `falando` depende do início confirmado de reprodução.
- Validação focada: 21 aprovados; execução integral de `test_interface_hud.py` travou no primeiro teste de TestClient e foi interrompida.

## Validação do Lote B (terminal normal)
- Suíte completa: 160 aprovados, 0 falhas, 3 rodadas seguidas, sem erro de PortAudio.
- Ajuste pós-Codex: test_estados_completos_hud simula captura ativa e reprodução confirmada.
- Testes de TestClient (que travam no sandbox) validados só no terminal normal.
- Pendente: teste ao vivo (Sim senhor, estado ouvindo, linha de latência, botão copiar).

## Fase 2 — Conversas e contexto persistente
- Migração idempotente adiciona `conversas` e `mensagens` com chave estrangeira em cascata e `PRAGMA foreign_keys=ON` por conexão.
- Histórico oferece CRUD, leitura ordenada e busca FTS5 com fallback LIKE; tabela `memorias` permanece sem gravação automática.
- Servidor retoma a conversa mais recente, permite iniciar outra, grava cada entrada/resposta uma vez e envia até 12 mensagens anteriores ao cérebro.
- Cérebro inclui o contexto recente no texto enviado ao agente, sem tratar conteúdo histórico como novos comandos.
- Testes focados: 10 aprovados, 0 falhas; persistência validada com bancos temporários.
