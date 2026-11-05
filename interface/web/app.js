/**
 * app.js - Cliente da Interface HUD do J.A.R.V.I.S.
 * Integração completa: Orbe reativa, Grafo de Conhecimento, Memória Persistente,
 * Pesquisa Web com Imagens reais, Controle do Linux e Diagnósticos.
 */

document.addEventListener('DOMContentLoaded', () => {
  const orbe = new OrbeJarvis('orbeCanvas');

  // Inicialização da Orbe Holográfica 3D Mark VII (Three.js)
  let orb3d = null;
  const mapaEstado3d = {
    'espera': 'standby', 'ouvindo': 'listening', 'autenticando': 'thinking',
    'pensando': 'thinking', 'processamento': 'processing', 'pesquisa': 'searching',
    'execucao': 'executing', 'falando': 'speaking', 'ativacao': 'done',
    'erro': 'error', 'alerta': 'error', 'standby': 'standby',
    'listening': 'listening', 'thinking': 'thinking', 'processing': 'processing',
    'searching': 'searching', 'executing': 'executing', 'speaking': 'speaking',
    'done': 'done', 'error': 'error'
  };

  function inicializarOrbe3D() {
    if (window.JarvisOrb && document.getElementById('orb') && !orb3d) {
      try {
        orb3d = window.JarvisOrb.mount('#orb', { quality: 0.8, maxDpr: 1.5 });
        orb3d.setState('standby');
        window.jarvisOrb3D = orb3d;
      } catch (err) {
        console.warn('Orbe 3D aguardando inicialização:', err);
      }
    }
  }
  inicializarOrbe3D();
  if (!orb3d) setTimeout(inicializarOrbe3D, 250);

  // Elementos Principais do HUD
  const statusTexto = document.getElementById('statusTexto');
  const statusDot = document.getElementById('statusDot');
  const micLevelBar = document.getElementById('micLevelBar');
  const micLabel = document.getElementById('micLabel');
  const sttStatus = document.getElementById('sttStatus');
  const btnModoConversa = document.getElementById('btnModoConversa');
  const ttsLevelBar = document.getElementById('ttsLevelBar');
  let estadoJarvisAtual = 'espera';
  let estadoVisualPreview = null;
  let timersInicializacao = [];
  
  const cpuBadge = document.getElementById('cpuBadge');
  const cpuText = document.getElementById('cpuText');
  const cpuFill = document.getElementById('cpuFill');
  const ramText = document.getElementById('ramText');
  const ramFill = document.getElementById('ramFill');

  const taskCard = document.getElementById('taskCard');
  const taskStatus = document.getElementById('taskStatus');
  const taskNome = document.getElementById('taskNome');
  const taskProgressFill = document.getElementById('taskProgressFill');
  const taskEstTime = document.getElementById('taskEstTime');
  const taskElapsedTime = document.getElementById('taskElapsedTime');
  const taskStepsList = document.getElementById('taskStepsList');
  const taskControls = document.getElementById('taskControls');
  const btnPausarTarefa = document.getElementById('btnPausarTarefa');
  const btnRetomarTarefa = document.getElementById('btnRetomarTarefa');
  const btnCancelarTarefa = document.getElementById('btnCancelarTarefa');
  let tarefaAtualId = null;

  const optionsCard = document.getElementById('optionsCard');
  const optionsContainer = document.getElementById('optionsContainer');
  const btnCancelarTudo = document.getElementById('btnCancelarTudo');

  const aiModelo = document.getElementById('aiModelo');
  const aiConsumo = document.getElementById('aiConsumo');
  const aiStatus = document.getElementById('aiStatus');
  const aiLatencia = document.getElementById('aiLatencia');
  const aiTokensUltima = document.getElementById('aiTokensUltima');

  const chatFeed = document.getElementById('chatFeed');
  const chatForm = document.getElementById('chatForm');
  const chatInput = document.getElementById('chatInput');
  const conversaSelect = document.getElementById('conversaSelect');
  const conversaBusca = document.getElementById('conversaBusca');
  const conversaStatus = document.getElementById('conversaStatus');
  let conversaAtualId = null;
  let temporizadorBuscaConversas = null;
  let configModelosAtual = {};

  const btnModoWidget = document.getElementById('btnModoWidget');
  const btnModoCompacto = document.getElementById('btnModoCompacto');
  const btnModoTelaCheia = document.getElementById('btnModoTelaCheia');

  // WebSocket
  let ws = null;
  let wsReconnectTimer = null;
  let wsHeartbeatTimer = null;
  let wsReconnectDelay = 1000;
  let modoJanelaAtual = 'compacto';
  const token = window.JARVIS_TOKEN || '';

  // =========================================================================
  // 1. GERENCIAMENTO DE ABAS E NAVEGAÇÃO
  // =========================================================================
  const tabs = document.querySelectorAll('.nav-tab');
  const panes = document.querySelectorAll('.tab-pane');

  function ativarAba(abaId) {
    const isGraph = abaId === 'grafo' || abaId === 'memoria';
    document.body.classList.toggle('graph-mode', isGraph);

    tabs.forEach(t => {
      const tabTarget = t.getAttribute('data-tab');
      t.classList.toggle('active', tabTarget === abaId);
      t.classList.toggle('on', tabTarget === abaId);
    });

    const graphView = document.getElementById('graphView');
    const memoryPanel = document.getElementById('memoryPanel');
    const graphViewTitle = document.getElementById('graphViewTitle');

    if (isGraph) {
      if (graphView) {
        graphView.hidden = false;
        graphView.style.display = 'flex';
      }
      if (memoryPanel) memoryPanel.hidden = (abaId !== 'memoria');
      if (graphViewTitle) {
        graphViewTitle.textContent = abaId === 'memoria' ? 'MEMÓRIA PERSISTENTE · VISUALIZAÇÃO DO GRAFO' : 'GRAFO DE CONHECIMENTO';
      }
      // O stage continua ativo e visível no topo (250px)
      const paneGeral = document.getElementById('pane-visao_geral');
      if (paneGeral) {
        paneGeral.classList.add('active');
        paneGeral.style.display = 'flex';
      }
      panes.forEach(p => {
        if (p.id !== 'pane-visao_geral') {
          p.classList.remove('active');
          p.style.display = 'none';
        }
      });
      if (abaId === 'memoria') carregarMemorias();
      if (abaId === 'grafo') { carregarGrafo(); iniciarAnimacaoGrafo(); }
      if (orb3d && typeof orb3d.resize === 'function') setTimeout(() => orb3d.resize(), 120);
    } else {
      if (graphView) {
        graphView.hidden = true;
        graphView.style.display = 'none';
      }
      panes.forEach(p => {
        const idEsperado = `pane-${abaId}`;
        const ativo = p.id === idEsperado;
        p.classList.toggle('active', ativo);
        p.style.display = ativo ? 'flex' : 'none';
      });
      if (abaId === 'visao_geral' && orb3d && typeof orb3d.resize === 'function') {
        setTimeout(() => orb3d.resize(), 120);
      } else if (abaId === 'sistema') {
        carregarDiretorio('~'); carregarStatusSistema(); carregarExecucoes(); carregarAutomacoes();
      } else if (abaId === 'configuracoes') {
        carregarConfiguracoes(); carregarExtensoes();
      }
    }
  }

  tabs.forEach(btn => {
    btn.addEventListener('click', () => {
      const aba = btn.getAttribute('data-tab');
      ativarAba(aba);
    });
  });

  // =========================================================================
  // 2. CONEXÃO WEBSOCKET EM TEMPO REAL
  // =========================================================================
  function conectarWS() {
    if (ws && (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN)) return;
    const protocolo = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${protocolo}//${window.location.host}/ws?token=${encodeURIComponent(token)}`;

    const socket = new WebSocket(url);
    ws = socket;

    socket.onopen = () => {
      if (wsReconnectTimer) clearTimeout(wsReconnectTimer);
      wsReconnectTimer = null;
      wsReconnectDelay = Math.max(1000, wsReconnectDelay / 2);
      if (wsHeartbeatTimer) clearInterval(wsHeartbeatTimer);
      wsHeartbeatTimer = setInterval(() => {
        if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ tipo: 'ping' }));
      }, 20000);
      if (statusDot) statusDot.classList.remove('conectando', 'desconectado');
      if (statusTexto) statusTexto.textContent = 'CONECTADO';
    };

    socket.onmessage = (event) => {
      try {
        const pacote = JSON.parse(event.data);
        processarPacoteWS(pacote);
      } catch (e) {
        console.error('Erro ao processar pacote WS:', e);
      }
    };

    socket.onclose = (event) => {
      if (ws !== socket) return;
      if (wsHeartbeatTimer) clearInterval(wsHeartbeatTimer);
      wsHeartbeatTimer = null;
      if (event.code === 4003) {
        // Token antigo após reiniciar o servidor: recarrega o HTML local,
        // que injeta o token novo, em vez de reconectar para sempre com o antigo.
        setTimeout(() => window.location.reload(), 250);
        return;
      }
      if (statusDot) statusDot.classList.add('conectando');
      if (statusTexto) statusTexto.textContent = 'CONECTANDO...';
      if (!wsReconnectTimer) {
        wsReconnectTimer = setTimeout(() => {
          wsReconnectTimer = null;
          wsReconnectDelay = Math.min(30000, wsReconnectDelay * 2);
          conectarWS();
        }, wsReconnectDelay);
      }
    };

    socket.onerror = () => {
      socket.close();
    };
  }

  function processarPacoteWS(pacote) {
    const tipo = pacote.tipo;
    const dados = pacote.dados;

    if (tipo === 'historico_conversa') {
      chatFeed.replaceChildren();
      for (const item of (Array.isArray(dados) ? dados : [])) {
        const origem = ['usuario', 'user'].includes(item.papel) ? 'usuario' : 'jarvis';
        adicionarMensagemChat(origem, item.texto || '');
      }
      return;
    }
    if (tipo === 'pong') return;

    if (tipo === 'snapshot') {
      for (const [k, v] of Object.entries(dados)) {
        aplicarEvento(k, v);
      }
    } else {
      aplicarEvento(tipo, dados);
    }
  }

  function aplicarEvento(tipo, dados) {
    switch (tipo) {
      case 'estado':
        atualizarEstadoVisual(dados);
        break;

      case 'nivel_voz_usuario':
        const nMic = parseFloat(dados) || 0.0;
        if (micLevelBar) micLevelBar.style.width = `${Math.min(100, Math.round(nMic * 100))}%`;
        const audioLevel = document.getElementById('audioLevel');
        if (audioLevel) audioLevel.textContent = `${Math.min(100, Math.round(nMic * 100))}%`;
        const holoBarSens1 = document.getElementById('holoBarSens1');
        if (holoBarSens1) holoBarSens1.style.width = `${Math.min(100, Math.round(Math.max(15, nMic * 100)))}%`;
        if (orb3d && typeof orb3d.setLevel === 'function') orb3d.setLevel(nMic);
        orbe.atualizarNiveisAudio(nMic, orbe.nivelTTS);
        break;

      case 'microfone_status':
        if (micLabel && dados) {
          micLabel.textContent = dados.status === 'erro' ? 'MIC IN: ERRO' :
            dados.status === 'conectado' ? 'MIC IN: ATIVO' : 'MIC IN: AGUARDANDO';
          micLabel.title = dados.mensagem || '';
        }
        const micStatus = document.getElementById('micStatus');
        if (micStatus && dados) {
          micStatus.textContent = dados.status === 'erro' ? 'ERRO' : dados.status === 'conectado' ? 'ATIVO' : 'DESLIGADO';
        }
        const holoSensorVal = document.getElementById('holoSensorVal');
        if (holoSensorVal && dados) {
          holoSensorVal.textContent = dados.status === 'conectado' ? 'ACTIVE' : 'STANDBY';
        }
        break;

      case 'modo_voz':
        if (btnModoConversa && dados) {
          btnModoConversa.setAttribute('aria-pressed', String(Boolean(dados.conversa_continua)));
          btnModoConversa.textContent = dados.conversa_continua ? '● ESCUTA ATIVA' : '◉ CONVERSA';
        }
        break;

      case 'stt_status':
        if (sttStatus && dados) {
          sttStatus.textContent = dados.status === 'pronto' ? `STT: ${dados.motor || 'PRONTO'}` : 'STT: INDISPONÍVEL';
          sttStatus.title = dados.status === 'pronto' ? 'Reconhecimento de fala pronto' : 'Verifique faster-whisper ou a conexão da API de voz.';
          sttStatus.classList.toggle('stt-error', dados.status !== 'pronto');
        }
        break;

      case 'nivel_voz_jarvis':
        const nTTS = parseFloat(dados) || 0.0;
        if (ttsLevelBar) ttsLevelBar.style.width = `${Math.min(100, Math.round(nTTS * 100))}%`;
        const ttsStatus = document.getElementById('ttsStatus');
        if (ttsStatus) ttsStatus.textContent = nTTS > 0.05 ? 'TRANSMITINDO' : '—';
        const ttsTag = document.getElementById('tts');
        if (ttsTag) ttsTag.textContent = nTTS > 0.05 ? 'FALANDO' : '—';
        const holoNeuralVal = document.getElementById('holoNeuralVal');
        if (holoNeuralVal) holoNeuralVal.textContent = nTTS > 0.05 ? 'SPEAKING' : 'READY';
        const holoBarNeur1 = document.getElementById('holoBarNeur1');
        if (holoBarNeur1) holoBarNeur1.style.width = `${Math.min(100, Math.round(Math.max(25, nTTS * 100)))}%`;
        if (orb3d && typeof orb3d.setLevel === 'function') orb3d.setLevel(nTTS);
        orbe.atualizarNiveisAudio(orbe.nivelMic, nTTS);
        break;

      case 'tarefa':
        atualizarTarefaHUD(dados);
        break;

      case 'opcoes':
        atualizarOpcoesHUD(dados);
        break;

      case 'mensagem':
        if (dados && dados.texto) {
          adicionarMensagemChat(dados.origem || 'jarvis', dados.texto);
        }
        break;

      case 'modelo_em_uso':
        if (dados && dados.modelo) {
          const contexto = Number(dados.contexto);
          aiModelo.textContent = `${dados.modelo} (${dados.provedor || 'Local'})${contexto > 0 ? ` · ${contexto.toLocaleString('pt-BR')} ctx` : ''}`;
        }
        break;

      case 'uso_do_dia':
        if (dados) {
          aiConsumo.textContent = `${dados.requisicoes || 0} req / ${dados.tokens || 0} tok`;
          const custo = document.getElementById('aiCusto');
          if (custo) custo.textContent = Number.isFinite(Number(dados.custo_usd_informado))
            ? `US$ ${Number(dados.custo_usd_informado).toFixed(6)} reportados (${dados.requisicoes_com_custo || 0} chamadas)`
            : (Number(dados.requisicoes) > 0 ? 'sem preço divulgado pelos provedores usados' : 'sem chamadas hoje');
        }
        break;

      case 'ia_status':
        if (dados && aiStatus) {
          const rotulos = {
            ocioso: 'SEM REQUISIÇÃO',
            em_andamento: 'EM ANDAMENTO',
            concluido: 'CONCLUÍDA',
            falha: 'FALHA NO PROVEDOR',
            indisponivel: 'SEM PROVEDOR DISPONÍVEL',
          };
          aiStatus.textContent = rotulos[dados.estado] || String(dados.estado || 'DESCONHECIDO').toUpperCase();
          aiStatus.title = dados.etapa || '';
          if (Number.isFinite(Number(dados.latencia_ms))) {
            aiLatencia.textContent = `${Number(dados.latencia_ms).toLocaleString('pt-BR')} ms`;
          }
          const temTokens = dados.tokens_disponiveis === true &&
            Number.isFinite(Number(dados.tokens_entrada)) && Number.isFinite(Number(dados.tokens_saida));
          aiTokensUltima.textContent = temTokens
            ? `${Number(dados.tokens_entrada)} entrada / ${Number(dados.tokens_saida)} saída`
            : (dados.estado === 'concluido' ? 'não informado pelo provedor' : aiTokensUltima.textContent);
          const custo = document.getElementById('aiCusto');
          const custoUltima = document.getElementById('aiCustoUltima');
          if (custoUltima && dados.estado === 'concluido') {
            custoUltima.textContent = Number.isFinite(Number(dados.custo_usd_informado))
              ? `US$ ${Number(dados.custo_usd_informado).toFixed(6)} · sessão US$ ${Number(dados.custo_sessao_usd_informado || 0).toFixed(6)}`
              : 'não informado pelo provedor desta chamada';
          }
        }
        break;

      case 'automacao_execucao':
        if (document.getElementById('pane-sistema')?.classList.contains('active')) carregarAutomacoes();
        break;

      case 'sistema':
        if (dados) {
          const cpu = Math.round(dados.cpu_percent || 0);
          const ram = Math.round(dados.ram_percent || 0);
          if (cpuBadge) cpuBadge.textContent = `CPU: ${cpu}%`;
          if (cpuText) cpuText.textContent = `${cpu}%`;
          if (cpuFill) cpuFill.style.width = `${cpu}%`;
          if (ramText) ramText.textContent = `${ram}%`;
          if (ramFill) ramFill.style.width = `${ram}%`;
          const holoBarCore1 = document.getElementById('holoBarCore1');
          if (holoBarCore1) holoBarCore1.style.width = `${cpu}%`;
          const holoBarCore2 = document.getElementById('holoBarCore2');
          if (holoBarCore2) holoBarCore2.style.width = `${ram}%`;
          const mCpu = document.getElementById('mCpu');
          const mCpuTxt = document.getElementById('mCpuTxt');
          const mRam = document.getElementById('mRam');
          const mRamTxt = document.getElementById('mRamTxt');
          if (mCpu) mCpu.style.width = `${cpu}%`;
          if (mCpuTxt) mCpuTxt.textContent = `${cpu}%`;
          if (mRam) mRam.style.width = `${ram}%`;
          if (mRamTxt) mRamTxt.textContent = `${ram}%`;
          const metricsBadge = document.getElementById('metricsBadge');
          if (metricsBadge) metricsBadge.textContent = 'TEMPO REAL';
          orbe.definirCPU(cpu);
        }
        break;

      case 'latencia':
        atualizarLatenciaAudio(dados);
        break;

      case 'cor':
        if (dados && dados.matiz_graus) {
          orbe.definirMatiz(dados.matiz_graus);
          document.documentElement.style.setProperty('--hue-base', dados.matiz_graus);
        }
        break;

      case 'janela':
        if (dados && dados.acao) {
          aplicarModoJanelaCSS(dados.acao);
        }
        break;

      case 'navegacao_aba':
        if (dados && dados.aba) {
          ativarAba(dados.aba);
        }
        break;

      case 'imagens_encontradas':
        if (dados) {
          renderizarResultadosPesquisa(dados);
        }
        break;
    }
  }

  function atualizarEstadoVisual(estado) {
    estadoJarvisAtual = estado;
    estadoVisualPreview = null;
    document.querySelectorAll('#markViiStateChips button').forEach(botao => botao.setAttribute('aria-pressed', 'false'));
    document.body.dataset.jarvisState = estado;
    orbe.definirEstado(estado);
    atualizarRotuloEstado(estado);
  }

  function atualizarRotuloEstado(estado) {
    document.body.dataset.jarvisState = estado;
    const st3d = mapaEstado3d[estado] || 'standby';
    if (orb3d && typeof orb3d.setState === 'function') orb3d.setState(st3d);
    const stateTxt = document.getElementById('stateTxt');
    if (stateTxt && window.JarvisOrb?.STATES?.[st3d]) {
      stateTxt.textContent = window.JarvisOrb.STATES[st3d].label;
    }
    const ttsTag = document.getElementById('tts');
    if (ttsTag) ttsTag.textContent = st3d === 'speaking' ? 'FALANDO' : '—';
    const reqTag = document.getElementById('req');
    if (reqTag) reqTag.textContent = st3d === 'standby' ? 'SEM REQUISIÇÃO' : st3d.toUpperCase();

    const titulos = {
      espera: 'ESPERA',
      repouso: 'REPOUSO',
      ativacao: 'ATIVADO',
      escuta: 'ESCUTANDO',
      ouvindo: 'OUVINDO',
      transcricao: 'TRANSCREVENDO',
      processamento: 'PROCESSANDO',
      pensando: 'PROCESSANDO',
      execucao: 'EXECUTANDO',
      falando: 'FALANDO',
      fala: 'FALANDO',
      autenticando: 'AUTENTICANDO',
      aguardando_senha: 'AGUARDANDO SENHA',
      aguardando_decisao: 'DECISÃO NECESSÁRIA',
      mudo: 'MUDO',
      bloqueado: 'BLOQUEADO',
      alerta: 'ALERTA',
      erro: 'ATENÇÃO',
    };
    if (statusTexto) statusTexto.textContent = titulos[estado] || estado.toUpperCase();
  }

  const estadosPreview = [
    ['espera', 'STANDBY'], ['ouvindo', 'ESCUTANDO'], ['pensando', 'PENSANDO'],
    ['processamento', 'PROCESSANDO'], ['pesquisa', 'PESQUISANDO'],
    ['execucao', 'EXECUTANDO'], ['falando', 'FALANDO'], ['ativacao', 'CONCLUÍDO'],
    ['erro', 'ERRO'],
  ];

  function preencherBotoesChips(container) {
    if (!container) return;
    container.replaceChildren();
    estadosPreview.forEach(([estado, rotulo]) => {
      const botao = document.createElement('button');
      botao.type = 'button';
      botao.dataset.state = mapaEstado3d[estado] || estado;
      botao.textContent = rotulo;
      botao.title = 'Prévia visual do estado; o próximo evento real restaura o estado';
      botao.setAttribute('aria-pressed', 'false');
      botao.addEventListener('click', () => {
        estadoVisualPreview = estado;
        document.querySelectorAll('#stateChips button, #markViiStateChips button').forEach(item => {
          item.setAttribute('aria-pressed', String(item.dataset.state === (mapaEstado3d[estado] || estado)));
        });
        orbe.definirEstado(estado);
        atualizarRotuloEstado(estado);
      });
      container.append(botao);
    });
  }
  preencherBotoesChips(document.getElementById('stateChips'));
  preencherBotoesChips(document.getElementById('markViiStateChips'));

  // Botões de layout e inicialização Mark VII
  const btnBoot = document.getElementById('bootBtn');
  if (btnBoot) {
    btnBoot.addEventListener('click', () => {
      if (orb3d && typeof orb3d.replayStartup === 'function') orb3d.replayStartup();
      atualizarEstadoVisual('execucao');
      setTimeout(() => atualizarEstadoVisual('espera'), 7600);
    });
  }

  const btnGraphBack = document.getElementById('graphBack');
  if (btnGraphBack) {
    btnGraphBack.addEventListener('click', () => ativarAba('visao_geral'));
  }

  const btnLayoutRestore = document.getElementById('layoutRestore');
  if (btnLayoutRestore) {
    btnLayoutRestore.addEventListener('click', () => {
      document.body.classList.remove('widget', 'compact');
      aplicarModoJanelaCSS('padrao');
      if (orb3d && typeof orb3d.resize === 'function') setTimeout(() => orb3d.resize(), 100);
    });
  }

  const btnLayoutCompact = document.getElementById('layoutCompact');
  if (btnLayoutCompact) {
    btnLayoutCompact.addEventListener('click', () => {
      document.body.classList.remove('widget');
      document.body.classList.add('compact');
      if (orb3d && typeof orb3d.resize === 'function') setTimeout(() => orb3d.resize(), 100);
    });
  }

  const btnLayoutWidget = document.getElementById('layoutWidget');
  if (btnLayoutWidget) {
    btnLayoutWidget.addEventListener('click', () => {
      document.body.classList.remove('compact');
      document.body.classList.add('widget');
      if (orb3d && typeof orb3d.resize === 'function') setTimeout(() => orb3d.resize(), 100);
    });
  }

  const btnInicializarMarkVII = document.getElementById('btnInicializarMarkVII');
  if (btnInicializarMarkVII) btnInicializarMarkVII.addEventListener('click', () => {
    if (orb3d && typeof orb3d.replayStartup === 'function') orb3d.replayStartup();
    timersInicializacao.forEach(clearTimeout);
    timersInicializacao = [];
    const painel = document.getElementById('markViiBoot');
    const titulo = document.getElementById('markViiBootTitle');
    const status = document.getElementById('markViiBootStatus');
    const progresso = document.getElementById('markViiBootProgress');
    const etapas = [
      ['ENERGIZANDO NÚCLEO HOLOGRÁFICO', 'ENERGIA PRIMÁRIA ESTÁVEL'],
      ['CONECTANDO SUBSISTEMAS', 'INTERFACE E EVENTOS CONECTADOS'],
      ['VERIFICANDO CANAIS DE VOZ', 'ENTRADA E SAÍDA DE ÁUDIO PRONTAS'],
      ['SINCRONIZANDO BASE DE CONHECIMENTO', 'GRAFO E MEMÓRIA DISPONÍVEIS'],
      ['CALIBRANDO MATRIZ VISUAL', 'TODOS OS SISTEMAS OPERACIONAIS'],
    ];
    painel.hidden = false;
    orbe.definirEstado('ativacao');
    etapas.forEach(([cabecalho, detalhe], i) => timersInicializacao.push(setTimeout(() => {
      titulo.textContent = cabecalho;
      status.textContent = detalhe;
      progresso.style.width = `${Math.round((i + 1) / etapas.length * 100)}%`;
      orbe.definirEstado(i < 2 ? 'execucao' : 'processamento');
    }, i * 850)));
    timersInicializacao.push(setTimeout(() => {
      painel.hidden = true;
      orbe.definirEstado(estadoVisualPreview || estadoJarvisAtual);
      timersInicializacao = [];
    }, etapas.length * 850 + 450));
  });

  function atualizarLatenciaAudio(dados) {
    const painel = document.getElementById('latenciaAudio');
    if (!painel || !dados || typeof dados !== 'object') return;
    const nomes = {
      fim_fala_ate_transcricao_ms: 'Fim da fala → transcrição',
      transcricao_ms: 'Transcrição',
      transcricao_ate_resposta_ms: 'Transcrição → resposta',
      cerebro_ms: 'Cérebro',
      resposta_ate_inicio_tts_ms: 'Resposta → início do TTS',
      fim_fala_ate_inicio_tts_ms: 'Fim da fala → início do TTS',
    };
    const linhas = Object.entries(nomes)
      .filter(([chave]) => Number.isFinite(Number(dados[chave])))
      .map(([chave, nome]) => `${nome}: ${Number(dados[chave]).toFixed(2)} ms`);
    painel.textContent = linhas.length ? linhas.join(' · ') : 'Sem etapas de latência disponíveis.';
  }

  // =========================================================================
  // 3. TAREFAS, MODO CONSULTIVO E CHAT
  // =========================================================================
  function atualizarTarefaHUD(tarefa) {
    if (!tarefa) {
      tarefaAtualId = null;
      if (taskControls) taskControls.hidden = true;
      taskStatus.textContent = 'OCIOSO';
      taskNome.textContent = 'Aguardando comando operacional...';
      taskProgressFill.style.width = '0%';
      taskEstTime.textContent = 'EST: --';
      taskElapsedTime.textContent = 'DEC: --';
      taskStepsList.innerHTML = '';
      return;
    }

    const statusTarefa = {
      planejada: 'AGUARDANDO CONFIRMAÇÃO',
      aguardando_confirmacao: 'AGUARDANDO CONFIRMAÇÃO',
      em_execucao: 'EM EXECUÇÃO',
      pausa_solicitada: 'PAUSA AO FINAL DA ETAPA',
      pausada: 'PAUSADA',
      concluida: 'CONCLUÍDA',
      nao_executada: 'NÃO EXECUTADA',
      falhou: 'FALHOU',
      cancelada: 'CANCELADA',
      interrompida: 'INTERROMPIDA NO ENCERRAMENTO'
    };
    taskStatus.textContent = statusTarefa[tarefa.status] || 'EM EXECUÇÃO';
    tarefaAtualId = tarefa.id || null;
    if (taskControls) {
      const ativo = Boolean(tarefa.id) && ['aguardando_confirmacao', 'em_execucao', 'pausa_solicitada'].includes(tarefa.status);
      const retomavel = ['pausada', 'interrompida'].includes(tarefa.status);
      taskControls.hidden = !(ativo || retomavel);
      if (btnPausarTarefa) btnPausarTarefa.hidden = tarefa.status !== 'em_execucao';
      if (btnRetomarTarefa) btnRetomarTarefa.hidden = !retomavel;
      if (btnCancelarTarefa) btnCancelarTarefa.hidden = !ativo;
    }
    taskNome.textContent = tarefa.nome || 'Executando tarefa...';
    const prog = Math.min(100, Math.max(0, Math.round(tarefa.progresso || 0)));
    taskProgressFill.style.width = `${prog}%`;
    taskEstTime.textContent = `EST: ${tarefa.tempo_estimado || '--'}`;
    taskElapsedTime.textContent = `DEC: ${tarefa.tempo_decorrido || '--'}`;

    if (Array.isArray(tarefa.status_etapas)) {
      taskStepsList.innerHTML = '';
      tarefa.status_etapas.forEach((etapa, idx) => {
        const li = document.createElement('li');
        li.className = `task-step-item ${etapa.status || 'pendente'}`;
        const icone = etapa.status === 'concluida' ? '✓' : etapa.status === 'em_andamento' ? '▶' : '○';
        const marcador = document.createElement('span');
        marcador.textContent = icone;
        const descricao = document.createElement('span');
        descricao.textContent = `Etapa ${idx + 1}: ${etapa.descricao || ''}`;
        li.append(marcador, descricao);
        taskStepsList.appendChild(li);
      });
    }
  }

  function atualizarOpcoesHUD(opcoes) {
    if (!opcoes || !Array.isArray(opcoes) || opcoes.length === 0) {
      optionsCard.style.display = 'none';
      optionsContainer.innerHTML = '';
      return;
    }

    optionsCard.style.display = 'block';
    optionsContainer.innerHTML = '';

    opcoes.forEach((opt) => {
      const btn = document.createElement('button');
      btn.className = `option-btn ${opt.recomendada ? 'recomendada' : ''}`;
      btn.innerHTML = `
        <div class="option-title">
          <span>Opção ${opt.id}: ${opt.nome || ''}</span>
          ${opt.recomendada ? '<span style="font-size: 0.65rem; color: var(--c-orange-light);">[RECOMENDADA]</span>' : ''}
        </div>
        ${opt.pros ? `<div class="option-pros">✓ ${opt.pros}</div>` : ''}
        ${opt.contras ? `<div class="option-contras">⚠ ${opt.contras}</div>` : ''}
      `;

      btn.addEventListener('click', () => {
        enviarMensagemWS('opcao_clicada', `Opção ${opt.id}`);
      });
      optionsContainer.appendChild(btn);
    });
  }

  btnCancelarTudo.addEventListener('click', () => {
    enviarMensagemWS('cancelar', 'cancelar');
  });

  async function acionarTarefa(acao) {
    if (!tarefaAtualId) return;
    try {
      const resposta = await fetch(`/api/tarefas/${encodeURIComponent(tarefaAtualId)}/${acao}`, { method: 'POST' });
      const dados = await resposta.json();
      if (!resposta.ok) throw new Error(dados.detail || 'A tarefa não pôde ser atualizada.');
      if (dados.id) atualizarTarefaHUD({
        id: dados.id, nome: `Testes controlados: ${dados.arquivo}`, status: dados.estado,
        etapa_atual: dados.etapa_atual, total_etapas: dados.etapas?.length || 2,
        progresso: dados.estado === 'concluida' ? 100 : Math.round(100 * dados.etapa_atual / (dados.etapas?.length || 2)),
        tempo_estimado: 'limite por etapa: 180s', tempo_decorrido: dados.atualizada_em,
        status_etapas: (dados.etapas || []).map((etapa) => ({
          descricao: etapa.acao === 'pytest' ? 'Executar pytest do arquivo autorizado' : 'Verificar diff sem alterações locais inesperadas',
          status: etapa.estado,
        })),
      });
    } catch (erro) {
      adicionarMensagemChat('system', erro.message || 'Falha ao atualizar a tarefa.');
    }
  }
  btnPausarTarefa?.addEventListener('click', () => acionarTarefa('pausar'));
  btnRetomarTarefa?.addEventListener('click', () => acionarTarefa('retomar'));
  btnCancelarTarefa?.addEventListener('click', () => acionarTarefa('cancelar'));

  chatForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const texto = chatInput.value.trim();
    if (!texto) return;
    // O servidor é a fonte única: ele publica a mensagem do usuário via evento 'mensagem'.
    // Não renderizar aqui, senão a mensagem aparece duas vezes.
    if (enviarMensagemWS('texto', texto)) {
      chatInput.value = '';
    } else {
      adicionarMensagemChat('system', 'Sem conexão com o núcleo. Mensagem não enviada.');
    }
  });

  btnModoConversa.addEventListener('click', () => {
    const ativar = btnModoConversa.getAttribute('aria-pressed') !== 'true';
    if (!enviarMensagemWS('modo_voz', { conversa_continua: ativar })) {
      adicionarMensagemChat('system', 'Sem conexão com a sessão de voz.');
    }
  });

  function enviarMensagemWS(tipo, dados) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      const pacote = { tipo, dados };
      if (['texto', 'opcao_clicada', 'cancelar'].includes(tipo)) {
        pacote.request_id = globalThis.crypto?.randomUUID?.() ||
          `${Date.now()}-${Math.random().toString(36).slice(2)}`;
      }
      ws.send(JSON.stringify(pacote));
      return true;
    }
    return false;
  }

  function adicionarMensagemChat(origem, texto) {
    const msgDiv = document.createElement('div');
    msgDiv.className = `chat-msg ${origem}`;
    const remetente = origem === 'usuario' ? 'VOCÊ' : origem === 'system' ? 'SISTEMA' : 'J.A.R.V.I.S.';
    const conteudo = document.createElement('span');
    conteudo.className = 'text';
    conteudo.textContent = texto;
    const copiar = document.createElement('button');
    copiar.type = 'button';
    copiar.className = 'hud-btn-mini copy-message';
    copiar.title = 'Copiar mensagem';
    copiar.setAttribute('aria-label', 'Copiar mensagem');
    copiar.textContent = 'COPIAR';
    copiar.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(String(texto));
        copiar.textContent = 'COPIADO';
      } catch (_erro) {
        copiar.textContent = 'ERRO';
      }
      window.setTimeout(() => { copiar.textContent = 'COPIAR'; }, 1000);
    });
    const cabecalho = document.createElement('span');
    cabecalho.className = 'sender';
    cabecalho.textContent = `${remetente}:`;
    msgDiv.append(cabecalho, document.createTextNode(' '), conteudo, copiar);
    chatFeed.appendChild(msgDiv);
    chatFeed.scrollTop = chatFeed.scrollHeight;
  }

  function statusConversa(texto, erro = false) {
    conversaStatus.textContent = texto;
    conversaStatus.style.color = erro ? '#ffb27a' : '';
  }

  async function carregarListaConversas(busca = '') {
    try {
      const resp = await fetch(`/api/conversas?busca=${encodeURIComponent(busca)}`);
      if (!resp.ok) throw new Error('Não foi possível carregar as conversas.');
      const conversas = await resp.json();
      const tituloAtivo = conversaSelect.selectedOptions[0]?.textContent || `Conversa ${conversaAtualId || ''}`;
      conversaSelect.replaceChildren();
      if (!conversas.length) {
        if (conversaAtualId !== null) {
          const ativa = document.createElement('option');
          ativa.value = String(conversaAtualId);
          ativa.textContent = `ATIVA · ${tituloAtivo}`;
          conversaSelect.appendChild(ativa);
          conversaSelect.value = ativa.value;
          return;
        }
        const vazio = document.createElement('option');
        vazio.value = '';
        vazio.textContent = busca ? 'Nenhuma conversa encontrada' : 'Sem conversas';
        conversaSelect.appendChild(vazio);
        return;
      }
      for (const conversa of conversas) {
        const option = document.createElement('option');
        option.value = String(conversa.id);
        option.textContent = conversa.titulo || `Conversa ${conversa.id}`;
        conversaSelect.appendChild(option);
      }
      const atualExiste = conversas.some(c => Number(c.id) === Number(conversaAtualId));
      if (conversaAtualId !== null && !atualExiste) {
        const ativa = document.createElement('option');
        ativa.value = String(conversaAtualId);
        ativa.textContent = `ATIVA · ${tituloAtivo}`;
        conversaSelect.prepend(ativa);
      }
      const escolhida = conversaAtualId !== null ? conversaAtualId : conversas[0].id;
      conversaSelect.value = String(escolhida);
      if (conversaAtualId === null && escolhida !== undefined) conversaAtualId = Number(escolhida);
    } catch (erro) {
      statusConversa(erro.message || 'Falha ao carregar conversas.', true);
    }
  }

  async function ativarConversa(id) {
    if (!id) return;
    statusConversa('Abrindo…');
    try {
      const resp = await fetch(`/api/conversas/${encodeURIComponent(id)}/ativar`, { method: 'POST' });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || 'Não foi possível abrir a conversa.');
      conversaAtualId = Number(dados.conversa.id);
      chatFeed.replaceChildren();
      for (const item of (dados.mensagens || [])) {
        const origem = ['usuario', 'user'].includes(item.papel) ? 'usuario' : 'jarvis';
        adicionarMensagemChat(origem, item.texto || '');
      }
      statusConversa('Conversa aberta');
      window.setTimeout(() => { if (conversaStatus.textContent === 'Conversa aberta') statusConversa(''); }, 1800);
    } catch (erro) {
      statusConversa(erro.message || 'Falha ao abrir conversa.', true);
    }
  }

  conversaSelect.addEventListener('change', () => ativarConversa(conversaSelect.value));
  conversaBusca.addEventListener('input', () => {
    window.clearTimeout(temporizadorBuscaConversas);
    temporizadorBuscaConversas = window.setTimeout(
      () => carregarListaConversas(conversaBusca.value.trim()), 180
    );
  });
  document.getElementById('btnNovaConversa').addEventListener('click', async () => {
    try {
      const resp = await fetch('/api/conversas', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || 'Não foi possível criar conversa.');
      conversaAtualId = Number(dados.id);
      await carregarListaConversas(conversaBusca.value.trim());
      await ativarConversa(conversaAtualId);
    } catch (erro) { statusConversa(erro.message || 'Falha ao criar conversa.', true); }
  });
  document.getElementById('btnRenomearConversa').addEventListener('click', async () => {
    const atual = conversaSelect.selectedOptions[0];
    if (!conversaAtualId || !atual) return;
    const titulo = window.prompt('Novo nome para esta conversa:', atual.textContent);
    if (!titulo || !titulo.trim()) return;
    try {
      const resp = await fetch(`/api/conversas/${conversaAtualId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ titulo: titulo.trim() }),
      });
      if (!resp.ok) throw new Error('Não foi possível renomear a conversa.');
      await carregarListaConversas(conversaBusca.value.trim());
      statusConversa('Conversa renomeada');
    } catch (erro) { statusConversa(erro.message || 'Falha ao renomear.', true); }
  });
  document.getElementById('btnExcluirConversa').addEventListener('click', async () => {
    if (!conversaAtualId || !window.confirm('Excluir esta conversa e todas as mensagens dela?')) return;
    try {
      const resp = await fetch(`/api/conversas/${conversaAtualId}`, { method: 'DELETE' });
      if (!resp.ok) throw new Error('Não foi possível excluir a conversa.');
      conversaAtualId = null;
      conversaBusca.value = '';
      await carregarListaConversas('');
      if (conversaAtualId) await ativarConversa(conversaAtualId);
      statusConversa('Conversa excluída');
    } catch (erro) { statusConversa(erro.message || 'Falha ao excluir.', true); }
  });

  function escapeHTML(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  // =========================================================================
  // 4. GRAFO DE CONHECIMENTO PERSISTENTE (INTERATIVO)
  // =========================================================================
  let grafoDados = { nos: [], arestas: [] };
  let grafoZoom = 1.0;
  let grafoPan = { x: 0, y: 0 };
  let noSelecionado = null;
  let grafoRotacao = 0;
  let grafoUltimoFrame = 0;
  let grafoAnimacaoAgendada = false;
  let grafoContextoGL = null;
  let grafoProgramaGL = null;
  let grafoBuffersGL = null;
  let grafoFpsFrames = 0;
  let grafoFpsInicio = 0;
  let grafoFpsAtual = 0;
  let grafoFpsAlvo = 30;

  const coresGrafo = {
    Usuario: '#46c2ff', Sistema: '#ff8800', Interface: '#ffaa00', Audio: '#22c55e',
    IA: '#a855f7', Seguranca: '#ef4444', Armazenamento: '#eab308',
    Ferramenta: '#06b6d4', Memória: '#f59e0b', documento: '#78d6ff',
  };

  function iniciarRenderizadorGrafoGL() {
    if (grafoContextoGL !== null || grafoProgramaGL !== null) return Boolean(grafoProgramaGL);
    const canvas = document.getElementById('grafoWebGL');
    if (!canvas.dataset.contextEvents) {
      canvas.dataset.contextEvents = 'true';
      canvas.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        grafoContextoGL = null;
        grafoProgramaGL = null;
        grafoBuffersGL = null;
        canvas.style.display = 'none';
        renderizarGrafo();
      });
      canvas.addEventListener('webglcontextrestored', () => {
        canvas.style.display = '';
        grafoContextoGL = null;
        grafoProgramaGL = null;
        grafoBuffersGL = null;
        renderizarGrafo();
      });
    }
    try {
      grafoContextoGL = canvas.getContext('webgl', { alpha: true, antialias: false, powerPreference: 'low-power' });
      if (!grafoContextoGL) return false;
      const gl = grafoContextoGL;
      const vertex = gl.createShader(gl.VERTEX_SHADER);
      gl.shaderSource(vertex, 'attribute vec3 a_pos; attribute vec4 a_cor; attribute float a_tamanho; varying vec4 v_cor; void main(){ gl_Position=vec4(a_pos,1.0); gl_PointSize=a_tamanho; v_cor=a_cor; }');
      gl.compileShader(vertex);
      if (!gl.getShaderParameter(vertex, gl.COMPILE_STATUS)) throw new Error('vertex shader');
      const fragment = gl.createShader(gl.FRAGMENT_SHADER);
      gl.shaderSource(fragment, 'precision mediump float; varying vec4 v_cor; void main(){ float d=length(gl_PointCoord-vec2(0.5))*2.0; if(d>1.0) discard; float brilho=pow(1.0-d,2.0); gl_FragColor=vec4(v_cor.rgb,v_cor.a*brilho); }');
      gl.compileShader(fragment);
      if (!gl.getShaderParameter(fragment, gl.COMPILE_STATUS)) throw new Error('fragment shader');
      grafoProgramaGL = gl.createProgram();
      gl.attachShader(grafoProgramaGL, vertex);
      gl.attachShader(grafoProgramaGL, fragment);
      gl.linkProgram(grafoProgramaGL);
      if (!gl.getProgramParameter(grafoProgramaGL, gl.LINK_STATUS)) throw new Error('program link');
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      grafoBuffersGL = [gl.createBuffer(), gl.createBuffer(), gl.createBuffer()];
      return true;
    } catch (erro) {
      console.info('WebGL do grafo indisponível; usando nós SVG acessíveis.', erro.message);
      grafoProgramaGL = null;
      return false;
    }
  }

  function corGrafo(tipo) { return coresGrafo[tipo] || '#ff8800'; }

  function renderizarPontosGrafoGL(nos, posicoes, largura, altura) {
    if (!iniciarRenderizadorGrafoGL()) return false;
    const gl = grafoContextoGL;
    const canvas = gl.canvas;
    const escala = Math.min(window.devicePixelRatio || 1, 1.5);
    const cw = Math.max(1, Math.round(largura * escala));
    const ch = Math.max(1, Math.round(altura * escala));
    if (canvas.width !== cw || canvas.height !== ch) { canvas.width = cw; canvas.height = ch; }
    gl.viewport(0, 0, cw, ch);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (!nos.length) return true;

    const vertices = new Float32Array(nos.length * 3);
    const cores = new Float32Array(nos.length * 4);
    const tamanhos = new Float32Array(nos.length);
    const pontoMax = gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE)[1];
    nos.forEach((no, indice) => {
      const p = posicoes[no.id];
      vertices[indice * 3] = (p.x / largura) * 2 - 1;
      vertices[indice * 3 + 1] = 1 - (p.y / altura) * 2;
      vertices[indice * 3 + 2] = Math.max(-0.8, Math.min(0.8, -(p.z || 0) * 0.55));
      const hex = corGrafo(no.tipo).slice(1);
      cores[indice * 4] = parseInt(hex.slice(0, 2), 16) / 255;
      cores[indice * 4 + 1] = parseInt(hex.slice(2, 4), 16) / 255;
      cores[indice * 4 + 2] = parseInt(hex.slice(4, 6), 16) / 255;
      cores[indice * 4 + 3] = 0.28 + (((p.z || 0) + 1) / 2) * 0.62;
      tamanhos[indice] = Math.min(pontoMax, (no.id === 'jarvis_core' ? 34 : 12 + (p.escala || 1) * 8) * escala);
    });

    gl.useProgram(grafoProgramaGL);
    const buffers = [
      ['a_pos', vertices, 3], ['a_cor', cores, 4], ['a_tamanho', tamanhos, 1],
    ];
    buffers.forEach(([nome, dados, componentes], indice) => {
      const buffer = grafoBuffersGL[indice];
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(gl.ARRAY_BUFFER, dados, gl.DYNAMIC_DRAW);
      const atributo = gl.getAttribLocation(grafoProgramaGL, nome);
      gl.enableVertexAttribArray(atributo);
      gl.vertexAttribPointer(atributo, componentes, gl.FLOAT, false, 0, 0);
    });
    gl.drawArrays(gl.POINTS, 0, nos.length);
    return true;
  }

  async function carregarGrafo() {
    try {
      const resp = await fetch('/api/grafo');
      if (resp.ok) {
        grafoDados = await resp.json();
        document.getElementById('grafoStatusBadge').textContent = 
          `${grafoDados.nos.length} nós / ${grafoDados.arestas.length} relações`;
        renderizarGrafo();

        // Enviar dados reais para o iframe do grafo holográfico 3D
        const gf = document.getElementById('graphFrame');
        if (gf && gf.contentWindow && Array.isArray(grafoDados.nos)) {
          try {
            const clusterMap = { 'Usuario': 0, 'Sistema': 1, 'Interface': 2, 'Audio': 3, 'IA': 4, 'Memória': 5, 'Ferramenta': 6 };
            gf.contentWindow.postMessage({
              type: 'jarvis:graph',
              action: 'update',
              nodes: grafoDados.nos.map(n => ({
                label: n.nome || n.label || n.id,
                cluster: clusterMap[n.tipo] ?? (n.cluster ?? 1),
                desc: n.descricao || '',
                id: n.id
              })),
              edges: (grafoDados.arestas || []).map(a => [a.de ?? a.origem, a.para ?? a.destino, a.tipo, a.descricao])
            }, '*');
          } catch (postErr) {
            console.warn('PostMessage grafo:', postErr);
          }
        }
      }
    } catch (e) {
      console.error('Erro ao carregar grafo:', e);
    }
  }

  function iniciarAnimacaoGrafo() {
    if (grafoAnimacaoAgendada || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    grafoAnimacaoAgendada = true;
    requestAnimationFrame(animarGrafo);
  }

  function animarGrafo(ts) {
    if (!document.getElementById('pane-grafo').classList.contains('active')) {
      grafoAnimacaoAgendada = false;
      return;
    }
    if (!grafoFpsInicio) grafoFpsInicio = ts;
    grafoFpsFrames += 1;
    if (ts - grafoFpsInicio >= 1000) {
      grafoFpsAtual = grafoFpsFrames * 1000 / (ts - grafoFpsInicio);
      const badge = document.getElementById('grafoFpsBadge');
      if (badge) badge.textContent = `FPS ${grafoFpsAtual.toFixed(0)} medidos`;
      grafoFpsFrames = 0;
      grafoFpsInicio = ts;
    }
    const intervalo = orbe.cpuAtual > 70 || (grafoFpsAtual > 0 && grafoFpsAtual < grafoFpsAlvo * 0.55)
      ? 100 : 1000 / grafoFpsAlvo;
    if (ts - grafoUltimoFrame >= intervalo) {
      grafoUltimoFrame = ts;
      grafoRotacao = (grafoRotacao + (orbe.cpuAtual > 70 ? 0.008 : 0.018)) % (Math.PI * 2);
      renderizarGrafo();
    }
    requestAnimationFrame(animarGrafo);
  }

  function renderizarGrafo() {
    const svg = document.getElementById('grafoSvg');
    const wrapper = document.getElementById('grafoCanvasArea');
    const w = wrapper.clientWidth || 800;
    const h = wrapper.clientHeight || 500;
    svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
    svg.innerHTML = '';

    const filtroTexto = (document.getElementById('grafoFiltroInput').value || '').toLowerCase();
    const filtroTipo = document.getElementById('grafoTipoFiltro').value;

    const nosFiltrados = grafoDados.nos.filter(n => {
      const passaTexto = !filtroTexto || n.nome.toLowerCase().includes(filtroTexto) || n.tipo.toLowerCase().includes(filtroTexto);
      const passaTipo = filtroTipo === 'todos' || n.tipo === filtroTipo;
      return passaTexto && passaTipo;
    });

    const nosIds = new Set(nosFiltrados.map(n => n.id));
    const arestasFiltradas = grafoDados.arestas.filter(a => nosIds.has(a.origem) && nosIds.has(a.destino));

    // Projeção esférica em 3D com rotação suave; os pontos vêm apenas do SQLite.
    const posicoes = {};
    const cx = w / 2 + grafoPan.x;
    const cy = h / 2 + grafoPan.y;
    const raioOrbita = Math.min(w, h) * 0.38 * grafoZoom;
    const totalNos = Math.max(1, nosFiltrados.length);
    const anguloDourado = Math.PI * (3 - Math.sqrt(5));

    nosFiltrados.forEach((no, idx) => {
      if (no.id === 'jarvis_core') {
        posicoes[no.id] = { x: cx, y: cy, z: 1, escala: 1.22 };
      } else {
        const esferaIdx = idx - (nosFiltrados.some(n => n.id === 'jarvis_core') && idx > 0 ? 1 : 0);
        const yEsfera = 1 - 2 * ((esferaIdx + 0.5) / Math.max(1, totalNos - (nosFiltrados.some(n => n.id === 'jarvis_core') ? 1 : 0)));
        const raioSecao = Math.sqrt(Math.max(0, 1 - yEsfera * yEsfera));
        const theta = esferaIdx * anguloDourado + grafoRotacao;
        const xEsfera = Math.cos(theta) * raioSecao;
        const zEsfera = Math.sin(theta) * raioSecao;
        const escalaZ = 0.78 + ((zEsfera + 1) / 2) * 0.34;
        posicoes[no.id] = {
          x: cx + xEsfera * raioOrbita * escalaZ,
          y: cy + yEsfera * raioOrbita * 0.78 * escalaZ,
          z: zEsfera,
          escala: escalaZ,
        };
      }
    });

    const webglAtivo = renderizarPontosGrafoGL(nosFiltrados, posicoes, w, h);
    const estadoRender = document.getElementById('grafoRenderBadge');
    if (estadoRender) estadoRender.textContent = webglAtivo ? 'Pontos WebGL' : 'Fallback SVG';

    // Grupo com zoom
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');

    // 1. Arestas
    arestasFiltradas.forEach(a => {
      const p1 = posicoes[a.origem];
      const p2 = posicoes[a.destino];
      if (p1 && p2) {
        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        line.setAttribute('x1', p1.x);
        line.setAttribute('y1', p1.y);
        line.setAttribute('x2', p2.x);
        line.setAttribute('y2', p2.y);
        line.setAttribute('stroke', 'hsla(var(--hue-base), 90%, 50%, 0.35)');
        line.setAttribute('stroke-width', '1.5');
        g.appendChild(line);
      }
    });

    // 2. Nós
    [...nosFiltrados].sort((a, b) => posicoes[a.id].z - posicoes[b.id].z).forEach(no => {
      const p = posicoes[no.id];
      if (!p) return;

      const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      circle.setAttribute('cx', p.x);
      circle.setAttribute('cy', p.y);
      circle.setAttribute('r', no.id === 'jarvis_core' ? 26 : 13 + (p.escala || 1) * 4);
      
      const cor = corGrafo(no.tipo);
      circle.setAttribute('fill', webglAtivo ? 'rgba(0,0,0,0)' : cor);
      circle.setAttribute('color', cor);
      circle.setAttribute('opacity', String(0.62 + ((p.z || 0) + 1) * 0.19));
      circle.setAttribute('stroke', '#ffffff');
      circle.setAttribute('stroke-width', no.id === noSelecionado?.id ? '3' : '1.5');
      circle.style.cursor = 'pointer';
      circle.setAttribute('role', 'button');
      circle.setAttribute('tabindex', '0');
      circle.setAttribute('aria-label', `Inspecionar ${no.nome}, ${no.tipo}`);

      const selecionarNo = () => {
        noSelecionado = no;
        renderizarGrafo();
        exibirInspecaoNo(no);
      };
      circle.addEventListener('click', selecionarNo);
      circle.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selecionarNo(); }
      });

      const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      label.setAttribute('x', p.x);
      label.setAttribute('y', p.y + (no.id === 'jarvis_core' ? 38 : 23 * (p.escala || 1)));
      label.setAttribute('fill', '#e2e8f0');
      label.setAttribute('font-size', '11');
      label.setAttribute('font-family', 'inherit');
      label.setAttribute('text-anchor', 'middle');
      label.textContent = no.nome;

      g.appendChild(circle);
      g.appendChild(label);
    });

    svg.appendChild(g);
  }

  function exibirInspecaoNo(no) {
    const body = document.getElementById('grafoInspectorBody');
    body.replaceChildren();
    const titulo = document.createElement('div');
    titulo.className = 'inspector-entity-title';
    titulo.textContent = no.nome;
    const meta = document.createElement('p');
    meta.className = 'text-muted';
    meta.textContent = `Tipo: ${no.tipo} · ID: ${no.id} · Criado em: ${no.criado_em || 'não registrado'}`;
    const descricao = document.createElement('p');
    descricao.textContent = no.descricao || 'Sem descrição cadastrada.';
    body.append(titulo, meta, descricao);

    const propriedades = document.createElement('table');
    propriedades.className = 'inspector-prop-table';
    for (const [chave, valor] of Object.entries(no.propriedades || {})) {
      const linha = propriedades.insertRow();
      linha.insertCell().textContent = chave;
      linha.insertCell().textContent = typeof valor === 'string' ? valor : JSON.stringify(valor);
    }
    body.appendChild(propriedades);

    const tituloRelacoes = document.createElement('h3');
    tituloRelacoes.className = 'card-title';
    tituloRelacoes.textContent = 'RELAÇÕES';
    body.appendChild(tituloRelacoes);
    const relacoes = grafoDados.arestas.filter(a => a.origem === no.id || a.destino === no.id);
    if (!relacoes.length) {
      const semRelacoes = document.createElement('p');
      semRelacoes.className = 'text-muted';
      semRelacoes.textContent = 'Nenhuma relação cadastrada.';
      body.appendChild(semRelacoes);
    }
    relacoes.forEach(aresta => {
      const linha = document.createElement('div');
      linha.className = 'grafo-relacao-item';
      const destino = grafoDados.nos.find(n => n.id === (aresta.origem === no.id ? aresta.destino : aresta.origem));
      const texto = document.createElement('span');
      texto.textContent = `${aresta.origem} — ${aresta.tipo} → ${aresta.destino}${destino ? ` (${destino.nome})` : ''}`;
      const editar = document.createElement('button');
      editar.type = 'button'; editar.className = 'hud-btn-mini'; editar.textContent = 'EDITAR';
      editar.addEventListener('click', () => editarRelacao(aresta));
      const excluir = document.createElement('button');
      excluir.type = 'button'; excluir.className = 'hud-btn-mini'; excluir.textContent = 'EXCLUIR';
      excluir.addEventListener('click', () => excluirRelacao(aresta));
      linha.append(texto, editar, excluir);
      body.appendChild(linha);
    });

    const acoes = document.createElement('div');
    acoes.className = 'grafo-inspector-actions';
    const editarNo = document.createElement('button');
    editarNo.type = 'button'; editarNo.className = 'hud-btn-sm'; editarNo.textContent = 'EDITAR PONTO';
    editarNo.addEventListener('click', () => editarPonto(no));
    const excluirNo = document.createElement('button');
    excluirNo.type = 'button'; excluirNo.className = 'hud-btn-sm'; excluirNo.textContent = 'EXCLUIR PONTO';
    excluirNo.addEventListener('click', () => excluirPonto(no));
    acoes.append(editarNo, excluirNo);
    body.appendChild(acoes);
  }

  function exibirAvisoGrafo(texto, erro = false) {
    const aviso = document.createElement('p');
    aviso.className = erro ? 'text-error' : 'text-muted';
    aviso.textContent = texto;
    document.getElementById('grafoInspectorBody').prepend(aviso);
  }

  function lerPropriedadesDialogo(valor) {
    try {
      const props = JSON.parse(valor || '{}');
      if (!props || Array.isArray(props) || typeof props !== 'object') throw new Error();
      return props;
    } catch (_) {
      window.alert('As propriedades precisam ser um objeto JSON válido.');
      return null;
    }
  }

  async function criarPonto() {
    const nome = window.prompt('Nome do ponto:');
    if (!nome?.trim()) return;
    const tipo = window.prompt('Categoria do ponto:');
    if (!tipo?.trim()) return;
    const descricao = window.prompt('Descrição (opcional):') || '';
    const propriedadesTexto = window.prompt('Propriedades em JSON (opcional):', '{}');
    if (propriedadesTexto === null) return;
    const propriedades = lerPropriedadesDialogo(propriedadesTexto);
    if (propriedades === null) return;
    try {
      const resp = await fetch('/api/grafo/nos', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nome: nome.trim(), tipo: tipo.trim(), descricao, propriedades }),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || 'Não foi possível criar o ponto.');
      await carregarGrafo();
      noSelecionado = dados;
      exibirInspecaoNo(dados);
    } catch (erro) { exibirAvisoGrafo(erro.message, true); }
  }

  async function editarPonto(no) {
    const nome = window.prompt('Nome do ponto:', no.nome);
    if (!nome?.trim()) return;
    const tipo = window.prompt('Categoria:', no.tipo);
    if (!tipo?.trim()) return;
    const descricao = window.prompt('Descrição:', no.descricao || '');
    if (descricao === null) return;
    const propriedadesTexto = window.prompt('Propriedades em JSON:', JSON.stringify(no.propriedades || {}, null, 2));
    if (propriedadesTexto === null) return;
    const propriedades = lerPropriedadesDialogo(propriedadesTexto);
    if (propriedades === null) return;
    try {
      const resp = await fetch(`/api/grafo/nos/${encodeURIComponent(no.id)}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nome: nome.trim(), tipo: tipo.trim(), descricao, propriedades }),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || 'Não foi possível editar o ponto.');
      await carregarGrafo();
      noSelecionado = dados;
      exibirInspecaoNo(dados);
    } catch (erro) { exibirAvisoGrafo(erro.message, true); }
  }

  async function excluirPonto(no) {
    if (!window.confirm(`Excluir “${no.nome}” e suas relações?`)) return;
    try {
      const resp = await fetch(`/api/grafo/nos/${encodeURIComponent(no.id)}`, { method: 'DELETE' });
      const dados = await resp.json();
      if (!resp.ok || !dados.sucesso) throw new Error(dados.detail || 'Não foi possível excluir o ponto.');
      noSelecionado = null;
      await carregarGrafo();
      document.getElementById('grafoInspectorBody').textContent = 'Ponto excluído. Relações dependentes também foram removidas.';
    } catch (erro) { exibirAvisoGrafo(erro.message, true); }
  }

  async function criarRelacao() {
    if (!noSelecionado) { exibirAvisoGrafo('Selecione um ponto de origem primeiro.', true); return; }
    const alvos = grafoDados.nos.filter(n => n.id !== noSelecionado.id)
      .map(n => `${n.id} — ${n.nome}`).join('\n');
    const destino = window.prompt(`ID do destino:\n${alvos}`);
    if (!destino) return;
    const tipo = window.prompt('Tipo de relação:');
    if (!tipo?.trim()) return;
    try {
      const resp = await fetch('/api/grafo/arestas', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ origem: noSelecionado.id, destino: destino.trim(), tipo: tipo.trim() }),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || 'Não foi possível criar a relação.');
      await carregarGrafo();
      const atualizado = grafoDados.nos.find(n => n.id === noSelecionado.id);
      noSelecionado = atualizado;
      exibirInspecaoNo(atualizado);
    } catch (erro) { exibirAvisoGrafo(erro.message, true); }
  }

  async function editarRelacao(aresta) {
    const origem = window.prompt(`Origem (ID):\n${grafoDados.nos.map(n => `${n.id} — ${n.nome}`).join('\n')}`, aresta.origem);
    if (!origem) return;
    const destino = window.prompt('Destino (ID):', aresta.destino);
    if (!destino) return;
    const tipo = window.prompt('Tipo:', aresta.tipo);
    if (!tipo?.trim()) return;
    const peso = Number(window.prompt('Peso numérico:', String(aresta.peso ?? 1)));
    if (!Number.isFinite(peso)) { window.alert('Peso inválido.'); return; }
    try {
      const resp = await fetch(`/api/grafo/arestas/${encodeURIComponent(aresta.id)}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ origem: origem.trim(), destino: destino.trim(), tipo: tipo.trim(), peso, propriedades: aresta.propriedades || {} }),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || 'Não foi possível atualizar a relação.');
      await carregarGrafo();
      const selecionado = grafoDados.nos.find(n => n.id === noSelecionado?.id);
      if (selecionado) { noSelecionado = selecionado; exibirInspecaoNo(selecionado); }
    } catch (erro) { exibirAvisoGrafo(erro.message, true); }
  }

  async function excluirRelacao(aresta) {
    if (!window.confirm(`Excluir a relação “${aresta.tipo}”?`)) return;
    try {
      const resp = await fetch(`/api/grafo/arestas/${encodeURIComponent(aresta.id)}`, { method: 'DELETE' });
      const dados = await resp.json();
      if (!resp.ok || !dados.sucesso) throw new Error(dados.detail || 'Não foi possível excluir a relação.');
      await carregarGrafo();
      const selecionado = grafoDados.nos.find(n => n.id === noSelecionado?.id);
      if (selecionado) { noSelecionado = selecionado; exibirInspecaoNo(selecionado); }
    } catch (erro) { exibirAvisoGrafo(erro.message, true); }
  }

  async function mostrarHistoricoGrafo() {
    try {
      const resp = await fetch('/api/grafo/historico?limite=100');
      if (!resp.ok) throw new Error('Não foi possível carregar o histórico.');
      const historico = await resp.json();
      const body = document.getElementById('grafoInspectorBody');
      body.replaceChildren();
      const titulo = document.createElement('div');
      titulo.className = 'inspector-entity-title'; titulo.textContent = 'HISTÓRICO DE ALTERAÇÕES';
      body.appendChild(titulo);
      historico.forEach(item => {
        const linha = document.createElement('pre');
        linha.className = 'grafo-historico-item';
        linha.textContent = `${item.criado_em} · ${item.operacao} ${item.entidade_tipo} ${item.entidade_id}\nANTES: ${JSON.stringify(item.antes)}\nDEPOIS: ${JSON.stringify(item.depois)}`;
        body.appendChild(linha);
      });
      if (!historico.length) body.append('Nenhuma alteração registrada.');
    } catch (erro) { exibirAvisoGrafo(erro.message, true); }
  }

  document.getElementById('btnGrafoNovoNo').addEventListener('click', criarPonto);
  document.getElementById('btnGrafoNovaRelacao').addEventListener('click', criarRelacao);
  document.getElementById('btnGrafoHistorico').addEventListener('click', mostrarHistoricoGrafo);

  document.getElementById('btnGrafoZoomIn').addEventListener('click', () => { grafoZoom *= 1.2; renderizarGrafo(); });
  document.getElementById('btnGrafoZoomOut').addEventListener('click', () => { grafoZoom /= 1.2; renderizarGrafo(); });
  document.getElementById('btnGrafoReset').addEventListener('click', () => { grafoZoom = 1.0; grafoPan = { x: 0, y: 0 }; renderizarGrafo(); });
  document.getElementById('btnGrafoRecarregar').addEventListener('click', carregarGrafo);
  document.getElementById('grafoFiltroInput').addEventListener('input', renderizarGrafo);
  document.getElementById('grafoTipoFiltro').addEventListener('change', renderizarGrafo);

  // Pan dragging no Grafo SVG
  let arrastandoGrafo = false;
  let posInicioArrasto = { x: 0, y: 0 };
  const wrapperGrafo = document.getElementById('grafoCanvasArea');
  wrapperGrafo.addEventListener('mousedown', (e) => {
    arrastandoGrafo = true;
    posInicioArrasto = { x: e.clientX - grafoPan.x, y: e.clientY - grafoPan.y };
  });
  window.addEventListener('mousemove', (e) => {
    if (arrastandoGrafo) {
      grafoPan.x = e.clientX - posInicioArrasto.x;
      grafoPan.y = e.clientY - posInicioArrasto.y;
      renderizarGrafo();
    }
  });
  window.addEventListener('mouseup', () => { arrastandoGrafo = false; });
  window.addEventListener('resize', () => {
    if (document.getElementById('pane-grafo').classList.contains('active')) renderizarGrafo();
  });

  // =========================================================================
  // 5. MEMÓRIA PERSISTENTE (CRUD SQLITE)
  // =========================================================================
  async function carregarMemorias() {
    try {
      const cat = document.getElementById('memoriaCategoriaSelect').value;
      const busca = document.getElementById('memoriaBuscaInput').value;
      const params = new URLSearchParams();
      if (cat && cat !== 'todas') params.append('categoria', cat);
      if (busca) params.append('busca', busca);

      const resp = await fetch(`/api/memorias?${params.toString()}`);
      if (resp.ok) {
        const memorias = await resp.json();
        document.getElementById('memoriaContadorBadge').textContent = `${memorias.length} memórias`;
        renderizarTabelaMemorias(memorias);

        // Atualizar painel lateral de memórias no modo grafo
        const memPanel = document.getElementById('memoryPanel');
        if (memPanel && Array.isArray(memorias)) {
          memPanel.replaceChildren();
          const head = document.createElement('div');
          head.className = 'mem-head';
          head.textContent = `MEMÓRIAS PERSISTIDAS (${memorias.length})`;
          memPanel.append(head);
          memorias.forEach(mem => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.innerHTML = `<span>${escapeHTML(mem.chave || mem.categoria)}</span><small>${escapeHTML((mem.conteudo || '').slice(0, 48))}...</small>`;
            btn.addEventListener('click', () => {
              const gf = document.getElementById('graphFrame');
              if (gf && gf.contentWindow) {
                gf.contentWindow.postMessage({ type: 'jarvis:graph', action: 'search', query: mem.chave || mem.conteudo || '' }, '*');
              }
            });
            memPanel.append(btn);
          });
        }
      }
    } catch (e) {
      console.error('Erro ao carregar memórias:', e);
    }
  }

  function renderizarTabelaMemorias(memorias) {
    const tbody = document.getElementById('corpoTabelaMemorias');
    if (!memorias || memorias.length === 0) {
      tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">Nenhuma memória encontrada no banco.</td></tr>';
      return;
    }

    tbody.innerHTML = '';
    memorias.forEach(mem => {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td>#${mem.id}</td>
        <td><strong>${escapeHTML(mem.chave)}</strong></td>
        <td><span class="badge-status">${escapeHTML(mem.categoria || 'geral')}</span></td>
        <td style="white-space: pre-wrap;">${escapeHTML(mem.conteudo)}</td>
        <td style="font-size: 0.7rem; color: var(--c-text-muted);">${escapeHTML(mem.atualizado_em)}</td>
        <td>
          <button class="hud-btn-mini btn-editar-mem" data-id="${mem.id}">EDITAR</button>
          <button class="hud-btn-mini btn-excluir-mem" data-id="${mem.id}" style="color: #f87171;">EXCLUIR</button>
        </td>
      `;

      tr.querySelector('.btn-editar-mem').addEventListener('click', () => abrirFormMemoria(mem));
      tr.querySelector('.btn-excluir-mem').addEventListener('click', () => excluirMemoria(mem.id));
      tbody.appendChild(tr);
    });
  }

  function abrirFormMemoria(mem = null) {
    const card = document.getElementById('memoriaFormCard');
    card.style.display = 'block';
    if (mem) {
      document.getElementById('memoriaFormTitulo').textContent = `EDITAR MEMÓRIA #${mem.id}`;
      document.getElementById('memoriaEditId').value = mem.id;
      document.getElementById('memoriaChaveInput').value = mem.chave;
      document.getElementById('memoriaFormCategoria').value = mem.categoria || 'geral';
      document.getElementById('memoriaConteudoInput').value = mem.conteudo;
    } else {
      document.getElementById('memoriaFormTitulo').textContent = 'GRAVAR NOVA MEMÓRIA';
      document.getElementById('memoriaEditId').value = '';
      document.getElementById('memoriaChaveInput').value = '';
      document.getElementById('memoriaFormCategoria').value = 'geral';
      document.getElementById('memoriaConteudoInput').value = '';
    }
  }

  document.getElementById('btnNovaMemoria').addEventListener('click', () => abrirFormMemoria());
  document.getElementById('btnFecharMemoriaForm').addEventListener('click', () => {
    document.getElementById('memoriaFormCard').style.display = 'none';
  });
  document.getElementById('btnCancelarMemoria').addEventListener('click', () => {
    document.getElementById('memoriaFormCard').style.display = 'none';
  });

  document.getElementById('btnSalvarMemoria').addEventListener('click', async () => {
    const id = document.getElementById('memoriaEditId').value;
    const chave = document.getElementById('memoriaChaveInput').value.trim();
    const categoria = document.getElementById('memoriaFormCategoria').value;
    const conteudo = document.getElementById('memoriaConteudoInput').value.trim();
    if (!conteudo) return alert('Por favor, informe o conteúdo da memória.');

    try {
      let resp;
      if (id) {
        resp = await fetch(`/api/memorias/${id}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ chave, categoria, conteudo }),
        });
      } else {
        resp = await fetch('/api/memorias', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ chave, categoria, conteudo }),
        });
      }

      if (resp.ok) {
        document.getElementById('memoriaFormCard').style.display = 'none';
        carregarMemorias();
      }
    } catch (e) {
      console.error('Erro ao salvar memória:', e);
    }
  });

  async function excluirMemoria(id) {
    if (!confirm(`Confirma a exclusão definitiva da memória #${id}?`)) return;
    try {
      const resp = await fetch(`/api/memorias/${id}`, { method: 'DELETE' });
      if (resp.ok) carregarMemorias();
    } catch (e) {
      console.error('Erro ao excluir memória:', e);
    }
  }

  document.getElementById('btnExportarMemorias').addEventListener('click', () => {
    window.open('/api/memorias/exportar', '_blank');
  });
  document.getElementById('btnRecarregarMemorias').addEventListener('click', carregarMemorias);
  document.getElementById('memoriaCategoriaSelect').addEventListener('change', carregarMemorias);
  document.getElementById('memoriaBuscaInput').addEventListener('input', carregarMemorias);

  // =========================================================================
  // 6. PESQUISA WEB & IMAGENS REAIS
  // =========================================================================
  async function executarPesquisa(termo) {
    if (!termo || !termo.trim()) return;
    const badge = document.getElementById('pesquisaStatusBadge');
    badge.textContent = 'Buscando...';

    try {
      const resp = await fetch(`/api/pesquisa?q=${encodeURIComponent(termo.trim())}`);
      if (resp.ok) {
        const dados = await resp.json();
        renderizarResultadosPesquisa(dados);
        badge.textContent = 'Concluído';
      } else {
        badge.textContent = `Erro ${resp.status}`;
      }
    } catch (e) {
      badge.textContent = 'Erro';
      console.error('Erro na pesquisa:', e);
    }
  }

  function renderizarResultadosPesquisa(dados) {
    const txtContainer = document.getElementById('pesquisaTextosContainer');
    const galeria = document.getElementById('pesquisaGaleriaContainer');
    const contadorBadge = document.getElementById('imagensContadorBadge');
    const miniConsulta = document.getElementById('visualConsulta');
    const miniTextos = document.getElementById('visualTextos');
    const miniImagens = document.getElementById('visualImagens');
    const textos = Array.isArray(dados.textos) ? dados.textos : [];
    const imagens = Array.isArray(dados.imagens) ? dados.imagens : [];

    txtContainer.innerHTML = '';
    galeria.innerHTML = '';
    miniTextos.replaceChildren();
    miniImagens.replaceChildren();
    miniConsulta.textContent = dados.consulta ? `Consulta: ${dados.consulta}` : 'Pesquisa recente';

    if (textos.length > 0) {
      textos.forEach(snip => {
        const card = document.createElement('div');
        card.className = 'snippet-card';
        const titulo = document.createElement('div');
        titulo.className = 'snippet-title';
        titulo.textContent = snip.titulo || 'Resultado sem título';
        const trecho = document.createElement('div');
        trecho.className = 'snippet-text';
        trecho.textContent = snip.snippet || '';
        card.append(titulo, trecho);
        const fonte = criarLinkWeb(snip.url, 'Acessar fonte original ↗', 'snippet-link');
        if (fonte) card.appendChild(fonte);
        txtContainer.appendChild(card);
      });
      textos.slice(0, 3).forEach(snip => {
        const item = document.createElement('div');
        item.className = 'visual-snippet';
        const titulo = document.createElement('strong');
        titulo.textContent = snip.titulo || 'Resultado sem título';
        const trecho = document.createElement('span');
        trecho.textContent = snip.snippet || '';
        item.append(titulo, trecho);
        miniTextos.appendChild(item);
      });
    } else {
      txtContainer.innerHTML = '<p class="text-muted">Nenhum resultado textual encontrado para esta consulta.</p>';
      miniTextos.innerHTML = '<span class="text-muted">Sem sínteses textuais.</span>';
    }

    if (imagens.length > 0) {
      contadorBadge.textContent = `${imagens.length} imagens`;
      imagens.forEach(img => {
        const card = document.createElement('div');
        card.className = 'imagem-card';
        const wrapper = document.createElement('div');
        wrapper.className = 'imagem-thumb-wrapper';
        const image = document.createElement('img');
        image.className = 'imagem-thumb';
        image.alt = img.titulo || 'Imagem pesquisada';
        image.loading = 'lazy';
        image.src = urlWebValida(img.thumbnail) || urlWebValida(img.url) || '';
        image.addEventListener('error', () => { image.alt = 'Imagem indisponível'; image.removeAttribute('src'); });
        wrapper.appendChild(image);
        wrapper.addEventListener('click', () => abrirImagem(img));
        wrapper.tabIndex = 0;
        wrapper.setAttribute('role', 'button');
        const info = document.createElement('div');
        info.className = 'imagem-info';
        const titulo = document.createElement('span');
        titulo.className = 'imagem-titulo';
        titulo.title = img.titulo || '';
        titulo.textContent = img.titulo || 'Imagem pesquisada';
        const fonte = criarLinkWeb(img.link_original || img.url, `Fonte: ${img.fonte || 'Web'} ↗`, 'imagem-fonte');
        info.appendChild(titulo);
        if (fonte) info.appendChild(fonte);
        card.append(wrapper, info);
        galeria.appendChild(card);
      });
      imagens.slice(0, 4).forEach(img => {
        const url = urlWebValida(img.thumbnail) || urlWebValida(img.url);
        if (!url) return;
        const button = document.createElement('button');
        button.className = 'visual-thumb';
        button.type = 'button';
        button.title = img.titulo || 'Abrir imagem';
        const image = document.createElement('img');
        image.src = url;
        image.alt = img.titulo || 'Imagem pesquisada';
        image.loading = 'lazy';
        button.appendChild(image);
        button.addEventListener('click', () => abrirImagem(img));
        miniImagens.appendChild(button);
      });
    } else {
      contadorBadge.textContent = '0 imagens';
      galeria.innerHTML = '<p class="text-muted">Nenhuma imagem real encontrada para os termos pesquisados.</p>';
    }
  }

  function urlWebValida(valor) {
    try {
      const url = new URL(valor);
      return ['http:', 'https:'].includes(url.protocol) ? url.href : '';
    } catch (_) { return ''; }
  }

  function criarLinkWeb(url, texto, classe) {
    const href = urlWebValida(url);
    if (!href) return null;
    const link = document.createElement('a');
    link.href = href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.className = classe;
    link.textContent = texto;
    return link;
  }

  function abrirImagem(img) {
    const url = urlWebValida(img.url) || urlWebValida(img.thumbnail);
    if (!url) return;
    document.getElementById('imagemModalImg').src = url;
    document.getElementById('imagemModalTitulo').textContent = img.titulo || 'Imagem pesquisada';
    const fonte = document.getElementById('imagemModalFonte');
    fonte.href = urlWebValida(img.link_original || img.url) || url;
    document.getElementById('imagemModal').hidden = false;
  }

  document.getElementById('btnExecutarPesquisa').addEventListener('click', () => {
    executarPesquisa(document.getElementById('pesquisaInput').value);
  });
  document.getElementById('pesquisaInput').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') executarPesquisa(e.target.value);
  });

  // Base documental local: cada trecho mantém nome, caminho e hash da fonte original.
  const conhecimentoLista = document.getElementById('conhecimentoResultados');
  const conhecimentoStatus = document.getElementById('conhecimentoStatus');
  let conhecimentoBuscaTimer = null;
  async function buscarConhecimento(termo = '') {
    try {
      const rota = termo.trim()
        ? `/api/conhecimento/busca?q=${encodeURIComponent(termo.trim())}`
        : '/api/conhecimento/documentos';
      const resp = await fetch(rota);
      if (!resp.ok) throw new Error(`Erro ${resp.status}`);
      const itens = await resp.json();
      conhecimentoLista.replaceChildren();
      if (!itens.length) {
        const vazio = document.createElement('p');
        vazio.className = 'text-muted';
        vazio.textContent = termo ? 'Nenhuma fonte local corresponde à busca.' : 'Nenhum documento indexado.';
        conhecimentoLista.append(vazio);
        conhecimentoStatus.textContent = 'Sem resultados';
        return;
      }
      itens.forEach(item => {
        const card = document.createElement('article');
        card.className = 'snippet-card';
        const titulo = document.createElement('strong');
        titulo.textContent = item.nome;
        const caminho = document.createElement('div');
        caminho.className = 'snippet-text';
        caminho.textContent = item.caminho;
        const trecho = document.createElement('p');
        trecho.className = 'snippet-text';
        trecho.textContent = item.trecho || `SHA-256: ${item.sha256}`;
        const excluir = document.createElement('button');
        excluir.type = 'button';
        excluir.className = 'hud-btn-action';
        excluir.textContent = 'REMOVER ÍNDICE';
        excluir.addEventListener('click', async () => {
          const resposta = await fetch(`/api/conhecimento/documentos/${encodeURIComponent(item.id)}`, { method: 'DELETE' });
          if (resposta.ok) buscarConhecimento(document.getElementById('conhecimentoBusca').value);
        });
        card.append(titulo, caminho, trecho, excluir);
        conhecimentoLista.append(card);
      });
      conhecimentoStatus.textContent = `${itens.length} fonte(s)`;
    } catch (erro) {
      conhecimentoStatus.textContent = 'Falha ao consultar';
      conhecimentoLista.replaceChildren();
      const mensagem = document.createElement('p');
      mensagem.className = 'text-muted';
      mensagem.textContent = erro.message;
      conhecimentoLista.append(mensagem);
    }
  }
  document.getElementById('btnIndexarDocumento').addEventListener('click', async () => {
    const campo = document.getElementById('conhecimentoCaminho');
    const caminho = campo.value.trim();
    if (!caminho) { conhecimentoStatus.textContent = 'Informe o caminho'; return; }
    conhecimentoStatus.textContent = 'Lendo e indexando…';
    try {
      const resp = await fetch('/api/conhecimento/documentos', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ caminho }),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || `Erro ${resp.status}`);
      conhecimentoStatus.textContent = `Indexado: ${dados.nome}`;
      campo.value = '';
      await buscarConhecimento(document.getElementById('conhecimentoBusca').value);
    } catch (erro) { conhecimentoStatus.textContent = erro.message; }
  });
  document.getElementById('conhecimentoBusca').addEventListener('input', evento => {
    clearTimeout(conhecimentoBuscaTimer);
    conhecimentoBuscaTimer = setTimeout(() => buscarConhecimento(evento.target.value), 180);
  });
  buscarConhecimento();

  // =========================================================================
  // 7. SISTEMA LINUX & PERMISSÕES
  // =========================================================================
  async function carregarStatusSistema() {
    try {
      const resp = await fetch('/api/sistema/status');
      if (resp.ok) {
        const dados = await resp.json();
        const tbody = document.getElementById('corpoTabelaProcessos');
        tbody.innerHTML = '';
        (dados.processos || []).forEach(p => {
          const tr = document.createElement('tr');
          tr.innerHTML = `<td>${p.pid}</td><td>${escapeHTML(p.nome)}</td><td>${p.cpu}%</td><td>${p.ram}%</td>`;
          tbody.appendChild(tr);
        });
      }
    } catch (e) {
      console.error('Erro ao carregar status do sistema:', e);
    }
  }

  async function carregarDiretorio(caminho) {
    try {
      document.getElementById('dirAtualBadge').textContent = caminho;
      const resp = await fetch(`/api/sistema/diretorio?caminho=${encodeURIComponent(caminho)}`);
      if (resp.ok) {
        const dados = await resp.json();
        const container = document.getElementById('dirListContainer');
        container.innerHTML = '';
        if (dados.sucesso && Array.isArray(dados.resultado)) {
          dados.resultado.forEach(item => {
            const div = document.createElement('div');
            div.className = 'dir-item';
            const icone = item.tipo === 'diretorio' ? '📁' : '📄';
            const nome = document.createElement('span');
            nome.className = 'dir-item-name';
            nome.textContent = `${icone} ${item.nome}`;
            const modificado = document.createElement('span');
            modificado.className = 'text-muted';
            modificado.textContent = item.modificado || '';
            div.append(nome, modificado);
            if (item.tipo === 'diretorio') {
              div.addEventListener('click', () => carregarDiretorio(`${caminho}/${item.nome}`));
            } else {
              div.addEventListener('dblclick', () => abrirEditorArquivo(`${caminho}/${item.nome}`));
              const acoes = document.createElement('span');
              acoes.className = 'dir-item-actions';
              const editar = document.createElement('button');
              editar.type = 'button';
              editar.textContent = 'EDITAR';
              editar.addEventListener('click', event => { event.stopPropagation(); abrirEditorArquivo(`${caminho}/${item.nome}`); });
              const baixar = document.createElement('button');
              baixar.type = 'button';
              baixar.textContent = '↓';
              baixar.title = 'Baixar arquivo';
              baixar.addEventListener('click', event => { event.stopPropagation(); baixarArquivo(`${caminho}/${item.nome}`); });
              acoes.append(editar, baixar);
              div.appendChild(acoes);
            }
            container.appendChild(div);
          });
        } else {
          container.innerHTML = `<div class="text-muted">${dados.resultado || 'Diretório vazio.'}</div>`;
        }
      }
    } catch (e) {
      console.error('Erro ao listar diretório:', e);
    }
  }

  let arquivoAtual = '';
  let arquivoConteudoOriginal = '';

  async function abrirEditorArquivo(caminho) {
    const modal = document.getElementById('editorArquivoModal');
    const status = document.getElementById('editorArquivoStatus');
    status.textContent = 'Carregando arquivo…';
    try {
      const resp = await fetch(`/api/sistema/arquivo?caminho=${encodeURIComponent(caminho)}`);
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || 'Não foi possível abrir o arquivo.');
      arquivoAtual = dados.caminho;
      document.getElementById('editorArquivoTitulo').textContent = arquivoAtual;
      document.getElementById('editorArquivoTexto').value = dados.conteudo;
      arquivoConteudoOriginal = dados.conteudo;
      status.textContent = 'Arquivo carregado. Alterações são gravadas com cópia de segurança.';
      modal.hidden = false;
      document.getElementById('editorArquivoTexto').focus();
    } catch (erro) {
      status.textContent = erro.message;
      if (!modal.hidden) return;
      adicionarMensagemChat('system', erro.message);
    }
  }

  function baixarArquivo(caminho) {
    const link = document.createElement('a');
    link.href = `/api/sistema/arquivo/baixar?caminho=${encodeURIComponent(caminho)}`;
    link.target = '_blank';
    link.rel = 'noopener';
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  document.getElementById('btnSalvarArquivo').addEventListener('click', async () => {
    if (!arquivoAtual || !confirm(`Salvar alterações em ${arquivoAtual}? Uma cópia .bak será mantida.`)) return;
    const status = document.getElementById('editorArquivoStatus');
    status.textContent = 'Salvando…';
    try {
      const resp = await fetch('/api/sistema/arquivo', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ caminho: arquivoAtual, conteudo: document.getElementById('editorArquivoTexto').value, confirmado: true }),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || 'Falha ao salvar.');
      status.textContent = dados.mensagem;
      arquivoConteudoOriginal = document.getElementById('editorArquivoTexto').value;
      carregarArquivosRapidos();
      carregarDiretorio(document.getElementById('dirAtualBadge').textContent);
    } catch (erro) { status.textContent = erro.message; }
  });

  document.getElementById('btnBaixarArquivo').addEventListener('click', () => {
    if (arquivoAtual) baixarArquivo(arquivoAtual);
  });

  async function carregarArquivosRapidos() {
    const painel = document.getElementById('arquivosRapidos');
    painel.replaceChildren();
    const diretorios = ['~/Documentos', '~/Downloads', '~/Documentos/Javis'];
    try {
      const respostas = await Promise.all(diretorios.map(async caminho => {
        const resp = await fetch(`/api/sistema/diretorio?caminho=${encodeURIComponent(caminho)}`);
        return resp.ok ? { caminho, ...(await resp.json()) } : { caminho, sucesso: false };
      }));
      const arquivos = respostas.filter(r => r.sucesso).flatMap(r => (r.resultado || [])
        .filter(item => item.tipo === 'arquivo').slice(0, 2)
        .map(item => ({ ...item, caminho: `${r.caminho}/${item.nome}` })));
      if (!arquivos.length) {
        painel.textContent = 'Nenhum arquivo autorizado encontrado nessas pastas.';
        painel.className = 'text-muted';
        return;
      }
      painel.className = '';
      arquivos.slice(0, 5).forEach(arquivo => {
        const row = document.createElement('div');
        row.className = 'quick-file-row';
        const nome = document.createElement('button');
        nome.className = 'quick-file-name';
        nome.textContent = arquivo.nome;
        nome.title = arquivo.caminho;
        nome.addEventListener('click', () => abrirEditorArquivo(arquivo.caminho));
        const baixar = document.createElement('button');
        baixar.textContent = '↓';
        baixar.title = 'Baixar arquivo';
        baixar.addEventListener('click', () => baixarArquivo(arquivo.caminho));
        row.append(nome, baixar);
        painel.appendChild(row);
      });
    } catch (_) { painel.textContent = 'Não foi possível acessar as pastas autorizadas.'; }
  }

  document.getElementById('btnAbrirArquivos').addEventListener('click', () => ativarAba('sistema'));
  document.getElementById('btnAbrirPesquisa').addEventListener('click', () => {
    ativarAba('pesquisa');
    document.getElementById('pesquisaInput').focus();
  });

  document.querySelectorAll('[data-close-modal]').forEach(button => {
    button.addEventListener('click', () => fecharModal(button.dataset.closeModal));
  });
  document.querySelectorAll('.hud-modal').forEach(modal => {
    modal.addEventListener('click', event => { if (event.target === modal) fecharModal(modal.id); });
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') document.querySelectorAll('.hud-modal:not([hidden])').forEach(modal => fecharModal(modal.id));
  });
  function fecharModal(id) {
    if (id === 'editorArquivoModal' && document.getElementById('editorArquivoTexto').value !== arquivoConteudoOriginal &&
        !confirm('Há alterações não salvas. Fechar o editor mesmo assim?')) return;
    document.getElementById(id).hidden = true;
  }

  document.querySelectorAll('.app-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const app = btn.getAttribute('data-app');
      try {
        const resp = await fetch('/api/sistema/executar-app', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ app }),
        });
        if (resp.ok) {
          const dados = await resp.json();
          adicionarMensagemChat('jarvis', dados.mensagem);
        }
      } catch (e) {
        console.error('Erro ao executar app:', e);
      }
    });
  });

  document.querySelectorAll('.dir-nav-bar button').forEach(btn => {
    btn.addEventListener('click', () => {
      const p = btn.getAttribute('data-caminho') || '~';
      carregarDiretorio(p);
    });
  });

  document.getElementById('btnAtualizarProcessos').addEventListener('click', carregarStatusSistema);

  let execucaoRelatorioAtual = '';
  async function carregarExecucoes() {
    const lista = document.getElementById('execucoesLista');
    try {
      const resp = await fetch('/api/execucoes?limite=100');
      const itens = await resp.json();
      if (!resp.ok) throw new Error(itens.detail || `Erro ${resp.status}`);
      lista.replaceChildren();
      if (!itens.length) {
        const opcao = document.createElement('option');
        opcao.textContent = 'Nenhuma execução registrada';
        opcao.value = '';
        lista.append(opcao);
        document.getElementById('execucaoRelatorio').textContent = 'O histórico começa com as próximas mensagens enviadas pelo chat.';
        execucaoRelatorioAtual = '';
        return;
      }
      itens.forEach(item => {
        const opcao = document.createElement('option');
        opcao.value = item.id;
        const solicitacao = String(item.solicitacao || '').replace(/\s+/g, ' ').slice(0, 72);
        opcao.textContent = `${item.estado} · ${item.tipo} · ${item.iniciada_em} · ${solicitacao}`;
        lista.append(opcao);
      });
      await carregarRelatorioExecucao(lista.value);
    } catch (erro) {
      document.getElementById('execucaoRelatorio').textContent = `Falha ao carregar execuções: ${erro.message}`;
    }
  }

  async function carregarRelatorioExecucao(id) {
    if (!id) return;
    try {
      const resp = await fetch(`/api/execucoes/${encodeURIComponent(id)}/relatorio`);
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || `Erro ${resp.status}`);
      execucaoRelatorioAtual = dados.relatorio;
      document.getElementById('execucaoRelatorio').textContent = execucaoRelatorioAtual;
    } catch (erro) { document.getElementById('execucaoRelatorio').textContent = erro.message; }
  }

  document.getElementById('execucoesLista').addEventListener('change', evento => carregarRelatorioExecucao(evento.target.value));
  document.getElementById('btnAtualizarExecucoes').addEventListener('click', carregarExecucoes);
  document.getElementById('btnCopiarRelatorioExecucao').addEventListener('click', async () => {
    if (!execucaoRelatorioAtual) return;
    try { await navigator.clipboard.writeText(execucaoRelatorioAtual); }
    catch (_) { document.getElementById('execucaoRelatorio').textContent += '\n\nNão foi possível acessar a área de transferência.'; }
  });
  document.getElementById('btnSalvarRelatorioExecucao').addEventListener('click', () => {
    if (!execucaoRelatorioAtual) return;
    const arquivo = new Blob([execucaoRelatorioAtual], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(arquivo);
    const link = document.createElement('a');
    link.href = url;
    link.download = `jarvis-execucao-${document.getElementById('execucoesLista').value}.txt`;
    link.click();
    URL.revokeObjectURL(url);
  });
  document.getElementById('btnExcluirExecucao').addEventListener('click', async () => {
    const lista = document.getElementById('execucoesLista');
    if (!lista.value || !window.confirm('Excluir permanentemente este relatório local?')) return;
    const resp = await fetch(`/api/execucoes/${encodeURIComponent(lista.value)}`, { method: 'DELETE' });
    if (resp.ok) await carregarExecucoes();
  });

  let historicoAutomacaoAtual = [];
  async function carregarAutomacoes() {
    const container = document.getElementById('automacoesLista');
    try {
      const resp = await fetch('/api/automacoes');
      const itens = await resp.json();
      if (!resp.ok) throw new Error(itens.detail || `Erro ${resp.status}`);
      container.replaceChildren();
      if (!itens.length) {
        const vazio = document.createElement('p');
        vazio.className = 'text-muted';
        vazio.textContent = 'Nenhuma automação configurada.';
        container.append(vazio);
        return;
      }
      itens.forEach(item => {
        const card = document.createElement('article');
        card.className = 'snippet-card';
        const titulo = document.createElement('strong');
        titulo.textContent = `${item.nome} · ${item.habilitada ? 'ATIVA' : 'PAUSADA'}`;
        const dados = document.createElement('p');
        dados.className = 'snippet-text';
        dados.textContent = `${item.tipo_descricao} · a cada ${Math.round(item.intervalo_segundos / 60)} min · próxima execução ${item.habilitada ? item.proxima_execucao : 'pausada'} · última ${item.ultima_execucao_estado || 'ainda não executada'}`;
        const acoes = document.createElement('div');
        acoes.className = 'toolbar-group';
        const botao = (rotulo, funcao) => {
          const b = document.createElement('button');
          b.type = 'button';
          b.className = 'hud-btn-mini';
          b.textContent = rotulo;
          b.addEventListener('click', funcao);
          return b;
        };
        acoes.append(
          botao('EXECUTAR AGORA', async () => {
            try {
              const resposta = await fetch(`/api/automacoes/${item.id}/executar`, { method: 'POST' });
              const resultado = await resposta.json();
              if (!resposta.ok) throw new Error(resultado.detail || `Erro ${resposta.status}`);
              document.getElementById('automacaoHistorico').textContent = JSON.stringify(resultado, null, 2);
              await carregarAutomacoes();
            } catch (erro) { document.getElementById('automacaoHistorico').textContent = erro.message; }
          }),
          botao(item.habilitada ? 'PAUSAR' : 'ATIVAR', async () => {
            const resposta = await fetch(`/api/automacoes/${item.id}`, {
              method: 'PUT', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ habilitada: !item.habilitada }),
            });
            if (resposta.ok) carregarAutomacoes();
          }),
          botao('HISTÓRICO', () => carregarHistoricoAutomacao(item.id)),
          botao('EXCLUIR', async () => {
            if (!window.confirm(`Excluir a automação “${item.nome}” e o histórico dela?`)) return;
            const resposta = await fetch(`/api/automacoes/${item.id}`, { method: 'DELETE' });
            if (resposta.ok) carregarAutomacoes();
          }),
        );
        card.append(titulo, dados, acoes);
        container.append(card);
      });
    } catch (erro) {
      container.replaceChildren();
      const falha = document.createElement('p');
      falha.className = 'text-muted';
      falha.textContent = `Falha ao carregar automações: ${erro.message}`;
      container.append(falha);
    }
  }

  async function carregarHistoricoAutomacao(id) {
    const painel = document.getElementById('automacaoHistorico');
    try {
      const resp = await fetch(`/api/automacoes/${id}/historico?limite=50`);
      const itens = await resp.json();
      if (!resp.ok) throw new Error(itens.detail || `Erro ${resp.status}`);
      historicoAutomacaoAtual = itens;
      painel.textContent = itens.length ? JSON.stringify(itens, null, 2) : 'Nenhuma execução registrada para esta rotina.';
    } catch (erro) { painel.textContent = erro.message; }
  }

  document.getElementById('btnCriarAutomacao').addEventListener('click', async () => {
    const nome = document.getElementById('automacaoNome').value.trim();
    const minutos = Number(document.getElementById('automacaoIntervalo').value);
    if (!nome || !Number.isInteger(minutos) || minutos < 1 || minutos > 43200) {
      document.getElementById('automacaoHistorico').textContent = 'Informe nome e intervalo inteiro entre 1 minuto e 30 dias.';
      return;
    }
    const botao = document.getElementById('btnCriarAutomacao');
    botao.disabled = true;
    try {
      const resp = await fetch('/api/automacoes', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nome, tipo: document.getElementById('automacaoTipo').value, intervalo_segundos: minutos * 60, habilitada: true }),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.detail || `Erro ${resp.status}`);
      document.getElementById('automacaoNome').value = '';
      document.getElementById('automacaoHistorico').textContent = `Agendada para ${dados.proxima_execucao}`;
      await carregarAutomacoes();
    } catch (erro) { document.getElementById('automacaoHistorico').textContent = erro.message; }
    finally { botao.disabled = false; }
  });
  document.getElementById('btnAtualizarAutomacoes').addEventListener('click', carregarAutomacoes);
  document.getElementById('btnCopiarHistoricoAutomacao').addEventListener('click', async () => {
    if (!historicoAutomacaoAtual.length) return;
    try { await navigator.clipboard.writeText(JSON.stringify(historicoAutomacaoAtual, null, 2)); }
    catch (_) { document.getElementById('automacaoHistorico').textContent += '\nNão foi possível acessar a área de transferência.'; }
  });
  document.getElementById('btnSalvarHistoricoAutomacao').addEventListener('click', () => {
    if (!historicoAutomacaoAtual.length) return;
    const blob = new Blob([JSON.stringify(historicoAutomacaoAtual, null, 2)], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'jarvis-historico-automacao.json';
    link.click();
    URL.revokeObjectURL(url);
  });

  // =========================================================================
  // 8. CONFIGURAÇÕES & DIAGNÓSTICOS EM TEMPO REAL
  // =========================================================================
  async function carregarConfiguracoes() {
    try {
      const resp = await fetch('/api/configuracoes');
      if (resp.ok) {
        const cfg = await resp.json();
        configModelosAtual = cfg.modelos || {};
        carregarSelecaoModelo(configModelosAtual, cfg.provedores || []);
        if (cfg.voz) {
          if (cfg.voz.palavra_ativacao) document.getElementById('cfgPalavraAtivacao').value = cfg.voz.palavra_ativacao;
          if (cfg.voz.sensibilidade) document.getElementById('cfgSensibilidade').value = cfg.voz.sensibilidade;
          if (cfg.voz.stt_modelo) document.getElementById('cfgSttModelo').value = cfg.voz.stt_modelo;
          if (cfg.voz.piper_modelo) document.getElementById('cfgPiperModelo').value = cfg.voz.piper_modelo;
          document.getElementById('cfgConversaContinua').checked = Boolean(cfg.voz.modo_conversa_inicio);
        }
        if (cfg.interface) {
          if (cfg.interface.matiz_graus) {
            document.getElementById('cfgMatizRange').value = cfg.interface.matiz_graus;
            document.getElementById('cfgMatizValor').textContent = `${cfg.interface.matiz_graus}°`;
          }
          if (cfg.interface.fps) {
            document.getElementById('cfgFps').value = cfg.interface.fps;
            grafoFpsAlvo = Math.max(30, Math.min(60, Number(cfg.interface.fps) || 30));
          }
        }
        if (cfg.pesquisa && typeof cfg.pesquisa.exibir_imagens_automatico === 'boolean') {
          document.getElementById('chkAutoImagens').checked = cfg.pesquisa.exibir_imagens_automatico;
        }
      }
    } catch (e) {
      console.error('Erro ao carregar configurações:', e);
    }
  }

  function carregarSelecaoModelo(modelos, provedores) {
    const roteamento = modelos.roteamento_manual || {};
    const disponiveis = provedores.filter(p => p.disponivel_configuracao);
    const provedorSelect = document.getElementById('cfgProvedorManual');
    provedorSelect.replaceChildren();
    disponiveis.forEach(p => {
      const option = document.createElement('option');
      option.value = p.id;
      option.textContent = `${p.provedor} · ${p.tipo === 'local' ? 'local configurado' : 'chave configurada'}`;
      option.dataset.modelos = JSON.stringify((p.modelos || []).filter(Boolean));
      provedorSelect.appendChild(option);
    });
    const wanted = disponiveis.some(p => p.id === roteamento.provedor)
      ? roteamento.provedor : (disponiveis[0]?.id || '');
    provedorSelect.value = wanted;
    document.getElementById('cfgRoteamentoModo').value = roteamento.modo === 'manual' ? 'manual' : 'automatico';
    document.getElementById('cfgFallbackProvedor').checked = roteamento.permitir_fallback !== false;
    document.getElementById('cfgSomenteLocal').checked = roteamento.somente_local === true;
    atualizarModelosManuais(roteamento.modelo || '');
    atualizarEstadoSelecaoManual();
    const ajuda = document.getElementById('cfgProvedorAjuda');
    ajuda.textContent = disponiveis.length
      ? 'APIs aparecem quando uma chave está configurada; Ollama é local. Conexão e disponibilidade do modelo são confirmadas na requisição.'
      : 'Nenhum provedor está configurado. Configure uma chave de API ou inicie o serviço Ollama local.';
  }

  function atualizarModelosManuais(modeloPreferido = '') {
    const provedor = document.getElementById('cfgProvedorManual');
    const modelos = document.getElementById('cfgModeloManual');
    const selecionado = provedor.selectedOptions[0];
    let lista = [];
    try { lista = JSON.parse(selecionado?.dataset.modelos || '[]'); } catch (_) { lista = []; }
    modelos.replaceChildren();
    lista.forEach(nome => {
      const option = document.createElement('option');
      option.value = nome;
      option.textContent = nome;
      modelos.appendChild(option);
    });
    if (lista.includes(modeloPreferido)) modelos.value = modeloPreferido;
  }

  function atualizarEstadoSelecaoManual() {
    const manual = document.getElementById('cfgRoteamentoModo').value === 'manual';
    document.getElementById('cfgProvedorManual').disabled = !manual;
    document.getElementById('cfgModeloManual').disabled = !manual;
    document.getElementById('cfgFallbackProvedor').disabled = !manual;
  }

  document.getElementById('cfgRoteamentoModo').addEventListener('change', atualizarEstadoSelecaoManual);
  document.getElementById('cfgProvedorManual').addEventListener('change', () => atualizarModelosManuais());

  document.getElementById('cfgMatizRange').addEventListener('input', (e) => {
    const val = parseInt(e.target.value, 10);
    document.getElementById('cfgMatizValor').textContent = `${val}°`;
    orbe.definirMatiz(val);
    document.documentElement.style.setProperty('--hue-base', val);
  });

  document.getElementById('btnSalvarTodasConfiguracoes').addEventListener('click', async () => {
    const voz = {
      palavra_ativacao: document.getElementById('cfgPalavraAtivacao').value.trim(),
      sensibilidade: parseFloat(document.getElementById('cfgSensibilidade').value) || 0.0035,
      stt_modelo: document.getElementById('cfgSttModelo').value,
      piper_modelo: document.getElementById('cfgPiperModelo').value.trim(),
      modo_conversa_inicio: document.getElementById('cfgConversaContinua').checked,
    };
    const iface = {
      matiz_graus: parseInt(document.getElementById('cfgMatizRange').value, 10) || 28,
      fps: parseInt(document.getElementById('cfgFps').value, 10) || 30,
    };
    grafoFpsAlvo = Math.max(30, Math.min(60, iface.fps));
    configModelosAtual.roteamento_manual = {
      modo: document.getElementById('cfgRoteamentoModo').value,
      provedor: document.getElementById('cfgProvedorManual').value,
      modelo: document.getElementById('cfgModeloManual').value,
      permitir_fallback: document.getElementById('cfgFallbackProvedor').checked,
      somente_local: document.getElementById('cfgSomenteLocal').checked,
    };

    try {
      const resp = await fetch('/api/configuracoes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          voz, interface: iface, modelos: configModelosAtual,
          pesquisa: { exibir_imagens_automatico: document.getElementById('chkAutoImagens').checked },
        }),
      });
      if (resp.ok) {
        const feedback = document.getElementById('cfgSalvoFeedback');
        feedback.style.display = 'inline-block';
        setTimeout(() => { feedback.style.display = 'none'; }, 3000);
      }
    } catch (e) {
      console.error('Erro ao salvar configurações:', e);
    }
  });

  async function carregarExtensoes() {
    const lista = document.getElementById('extensoesLista');
    try {
      const resp = await fetch('/api/extensoes');
      const extensoes = await resp.json();
      if (!resp.ok) throw new Error(extensoes.detail || `Erro ${resp.status}`);
      lista.replaceChildren();
      extensoes.forEach(extensao => {
        const card = document.createElement('article');
        card.className = 'snippet-card';
        const titulo = document.createElement('strong');
        titulo.textContent = `${extensao.nome} · ${extensao.estado.toUpperCase()}`;
        const finalidade = document.createElement('p');
        finalidade.className = 'snippet-text';
        finalidade.textContent = extensao.finalidade;
        const ferramentas = document.createElement('p');
        ferramentas.className = 'snippet-text';
        ferramentas.textContent = `Ferramentas: ${extensao.ferramentas.map(f => f.id).join(', ')} · Permissões: ${extensao.permissoes.join(', ') || 'nenhuma'}`;
        const dependencias = document.createElement('p');
        dependencias.className = 'snippet-text';
        dependencias.textContent = extensao.dependencias_ausentes.length
          ? `Dependências ausentes: ${extensao.dependencias_ausentes.join(', ')}`
          : `Dependências verificadas: ${extensao.dependencias.join(', ') || 'nenhuma'}`;
        const testes = document.createElement('p');
        testes.className = 'snippet-text';
        testes.textContent = `Testes associados: ${extensao.testes.filter(t => t.presente).map(t => t.caminho).join(', ') || 'nenhum arquivo de teste encontrado'}`;
        card.append(titulo, finalidade, ferramentas, dependencias, testes);
        lista.append(card);
      });
      if (!extensoes.length) lista.textContent = 'Nenhuma extensão registrada.';
    } catch (erro) {
      lista.textContent = `Falha ao consultar extensões: ${erro.message}`;
    }
  }

  document.getElementById('btnAtualizarExtensoes').addEventListener('click', carregarExtensoes);

  // Diagnósticos
  document.getElementById('btnDiagMicrofone').addEventListener('click', async () => {
    const box = document.getElementById('diagResultsBox');
    box.innerHTML = '<span class="text-muted">Gravando amostra de 2 segundos do microfone para análise de sinal...</span>';
    try {
      const resp = await fetch('/api/diagnosticos/microfone', { method: 'POST' });
      if (resp.ok) {
        const dados = await resp.json();
        box.innerHTML = `
          <div><strong>Diagnóstico do Microfone:</strong> ${dados.sucesso ? '✅ Operacional' : '❌ Falha'}</div>
          <div>RMS detectado: ${dados.rms || 0} | Pico: ${dados.pico || 0} dB</div>
          <div>Avaliação do Sinal: <strong>${dados.status || '--'}</strong></div>
          <div style="font-size: 0.72rem; color: var(--c-text-muted);">${dados.mensagem}</div>
        `;
      }
    } catch (e) {
      box.innerHTML = `<span style="color: #ef4444;">Erro ao testar microfone: ${e}</span>`;
    }
  });

  document.getElementById('btnDiagFalante').addEventListener('click', async () => {
    const box = document.getElementById('diagResultsBox');
    box.innerHTML = '<span class="text-muted">Executando teste vocal com sintetizador e saída de áudio...</span>';
    try {
      const resp = await fetch('/api/diagnosticos/alto-falante', { method: 'POST' });
      if (resp.ok) {
        const dados = await resp.json();
        box.innerHTML = `
          <div><strong>Diagnóstico de Reprodução:</strong> ${dados.sucesso ? '✅ Sucesso' : '❌ Falha'}</div>
          <div>${dados.mensagem}</div>
        `;
      }
    } catch (e) {
      box.innerHTML = `<span style="color: #ef4444;">Erro ao testar alto-falantes: ${e}</span>`;
    }
  });

  document.getElementById('btnDiagIA').addEventListener('click', async () => {
    const box = document.getElementById('diagResultsBox');
    box.innerHTML = '<span class="text-muted">Testando resposta e fallback de conexão com os provedores de inteligência...</span>';
    try {
      const resp = await fetch('/api/diagnosticos/llm', { method: 'POST' });
      if (resp.ok) {
        const dados = await resp.json();
        const statusProvedores = (dados.provedores || []).map((p) => {
          const credencial = p.tipo === 'local'
            ? 'local'
            : p.credencial_configurada ? 'chave configurada' : 'sem chave';
          return `${escapeHTML(p.provedor)}: ${credencial}`;
        }).join(' | ');
        box.innerHTML = `
          <div><strong>Conexão IA:</strong> ${dados.sucesso ? '✅ Operacional' : '❌ Indisponível'}</div>
          <div>Provedor: <strong>${dados.provedor}</strong> | Modelo: <strong>${dados.modelo}</strong></div>
          <div>Provedores: ${statusProvedores || 'nenhum configurado'}</div>
          <div style="margin-top: 4px; color: var(--c-orange-light);">"${dados.resposta || dados.mensagem_erro}"</div>
        `;
      }
    } catch (e) {
      box.innerHTML = `<span style="color: #ef4444;">Erro ao testar IA: ${e}</span>`;
    }
  });

  // =========================================================================
  // 9. CONTROLES DE JANELA (COMPACTO / WIDGET / FULLSCREEN)
  // =========================================================================
  btnModoWidget.addEventListener('click', () => {
    enviarMensagemWS('comando_janela', { acao: 'widget' });
    aplicarModoJanelaCSS('widget');
  });

  btnModoCompacto.addEventListener('click', () => {
    enviarMensagemWS('comando_janela', { acao: 'compacto' });
    aplicarModoJanelaCSS('compacto');
  });

  btnModoTelaCheia.addEventListener('click', () => {
    const modo = modoJanelaAtual === 'tela_cheia' ? 'compacto' : 'tela_cheia';
    enviarMensagemWS('comando_janela', { acao: modo });
    aplicarModoJanelaCSS(modo);
  });

  carregarArquivosRapidos();

  function aplicarModoJanelaCSS(modo) {
    if (modo === 'modo_tela_cheia') modo = 'tela_cheia';
    if (modo === 'modo_compacto') modo = 'compacto';
    if (modo === 'modo_widget') modo = 'widget';
    document.body.classList.remove('modo-widget', 'modo-compacto', 'modo-tela-cheia');
    if (modo === 'widget' || modo === 'modo_widget') {
      document.body.classList.add('modo-widget');
    } else if (modo === 'compacto' || modo === 'modo_compacto') {
      document.body.classList.add('modo-compacto');
    } else if (modo === 'tela_cheia' || modo === 'modo_tela_cheia') {
      document.body.classList.add('modo-tela-cheia');
    }
    if (['tela_cheia', 'compacto', 'widget'].includes(modo)) modoJanelaAtual = modo;
    btnModoTelaCheia.textContent = modoJanelaAtual === 'tela_cheia' ? 'RESTAURAR' : 'TELA CHEIA';
    btnModoTelaCheia.title = modoJanelaAtual === 'tela_cheia' ? 'Restaurar janela' : 'Ativar tela cheia';
    setTimeout(() => orbe.redimensionar(), 100);
  }

  // Atalho para busca holográfica rápida
  const btnQuickSearch = document.getElementById('quickSearchBtn');
  if (btnQuickSearch) {
    btnQuickSearch.addEventListener('click', () => {
      ativarAba('pesquisa');
      const inp = document.getElementById('pesquisaInput');
      if (inp) inp.focus();
    });
  }

  // Medição contínua do FPS real da interface
  const fpsText = document.getElementById('fpsText');
  const fpsFill = document.getElementById('fpsFill');
  setInterval(() => {
    if (typeof orbe !== 'undefined' && orbe.fpsMedido) {
      const fps = Math.round(orbe.fpsMedido);
      if (fpsText) fpsText.textContent = `${fps} FPS`;
      if (fpsFill) fpsFill.style.width = `${Math.min(100, Math.round((fps / 60) * 100))}%`;
    }
  }, 500);

  // Inicializar WebSocket e HUD
  fetch('/api/configuracoes').then(resp => resp.ok ? resp.json() : null).then(cfg => {
    if (cfg?.interface?.modo_janela) aplicarModoJanelaCSS(cfg.interface.modo_janela);
  }).catch(() => {});
  carregarListaConversas();
  conectarWS();
});
