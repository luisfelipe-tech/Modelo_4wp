/**
 * app.js - Cliente da Interface HUD do J.A.R.V.I.S.
 * Conecta via WebSocket, sincroniza telemetria em tempo real, gerencia o chat
 * e os botões de decisão consultiva.
 */

document.addEventListener('DOMContentLoaded', () => {
  const orbe = new OrbeJarvis('orbeCanvas');

  // Elementos do DOM
  const statusTexto = document.getElementById('statusTexto');
  const statusDot = document.getElementById('statusDot');
  const micLevelBar = document.getElementById('micLevelBar');
  const ttsLevelBar = document.getElementById('ttsLevelBar');
  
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

  const optionsCard = document.getElementById('optionsCard');
  const optionsContainer = document.getElementById('optionsContainer');
  const btnCancelarTudo = document.getElementById('btnCancelarTudo');

  const aiModelo = document.getElementById('aiModelo');
  const aiConsumo = document.getElementById('aiConsumo');

  const chatFeed = document.getElementById('chatFeed');
  const chatForm = document.getElementById('chatForm');
  const chatInput = document.getElementById('chatInput');

  const btnModoWidget = document.getElementById('btnModoWidget');
  const btnModoCompacto = document.getElementById('btnModoCompacto');
  const btnModoTelaCheia = document.getElementById('btnModoTelaCheia');

  // WebSocket
  let ws = null;
  const token = window.JARVIS_TOKEN || '';

  function conectarWS() {
    const protocolo = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${protocolo}//${window.location.host}/ws?token=${encodeURIComponent(token)}`;

    ws = new WebSocket(url);

    ws.onopen = () => {
      adicionarMensagemChat('system', 'Conexão neural com o núcleo estabelecida.');
      atualizarEstadoVisual('espera');
    };

    ws.onmessage = (event) => {
      try {
        const pacote = JSON.parse(event.data);
        processarPacoteWS(pacote);
      } catch (e) {
        console.error('Erro ao processar pacote WS:', e);
      }
    };

    ws.onclose = () => {
      adicionarMensagemChat('system', 'Conexão interrompida. Reconectando...');
      atualizarEstadoVisual('mudo');
      setTimeout(conectarWS, 2000);
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  function processarPacoteWS(pacote) {
    const tipo = pacote.tipo;
    const dados = pacote.dados;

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
        micLevelBar.style.width = `${Math.min(100, Math.round(nMic * 100))}%`;
        orbe.atualizarNiveisAudio(nMic, orbe.nivelTTS);
        break;

      case 'nivel_voz_jarvis':
        const nTTS = parseFloat(dados) || 0.0;
        ttsLevelBar.style.width = `${Math.min(100, Math.round(nTTS * 100))}%`;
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
          aiModelo.textContent = `${dados.modelo} (${dados.provedor || 'Local'})`;
        }
        break;

      case 'uso_do_dia':
        if (dados) {
          aiConsumo.textContent = `${dados.requisicoes || 0} req / ${dados.tokens || 0} tok`;
        }
        break;

      case 'sistema':
        if (dados) {
          const cpu = Math.round(dados.cpu_percent || 0);
          const ram = Math.round(dados.ram_percent || 0);
          cpuBadge.textContent = `CPU: ${cpu}%`;
          cpuText.textContent = `${cpu}%`;
          cpuFill.style.width = `${cpu}%`;
          ramText.textContent = `${ram}%`;
          ramFill.style.width = `${ram}%`;
          // Passa CPU para a orbe ajustar qualidade de renderização
          orbe.definirCPU(cpu);
        }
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
    }
  }

  function atualizarEstadoVisual(estado) {
    orbe.definirEstado(estado);
    const titulos = {
      espera: 'ESPERA',
      ativacao: 'ATIVADO',
      ouvindo: 'OUVINDO',
      autenticando: 'AUTENTICANDO',
      aguardando_senha: 'AGUARDANDO SENHA',
      pensando: 'PROCESSANDO',
      processando: 'PROCESSANDO',
      falando: 'FALANDO',
      aguardando_decisao: 'DECISÃO NECESSÁRIA',
      mudo: 'MUDO',
      bloqueado: 'BLOQUEADO',
      alerta: 'ALERTA',
      erro: 'ATENÇÃO',
    };
    statusTexto.textContent = titulos[estado] || estado.toUpperCase();
  }

  function atualizarTarefaHUD(tarefa) {
    if (!tarefa) {
      taskStatus.textContent = 'OCIOSO';
      taskNome.textContent = 'Aguardando comando operacional...';
      taskProgressFill.style.width = '0%';
      taskEstTime.textContent = 'EST: --';
      taskElapsedTime.textContent = 'DEC: --';
      taskStepsList.innerHTML = '';
      return;
    }

    taskStatus.textContent = 'EM EXECUÇÃO';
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
        li.innerHTML = `<span>${icone}</span><span>Etapa ${idx + 1}: ${etapa.descricao || ''}</span>`;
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
        optionsCard.style.display = 'none';
      });

      optionsContainer.appendChild(btn);
    });
  }

  btnCancelarTudo.addEventListener('click', () => {
    enviarMensagemWS('cancelar', true);
    optionsCard.style.display = 'none';
  });

  function adicionarMensagemChat(origem, texto) {
    const div = document.createElement('div');
    div.className = `chat-msg ${origem}`;

    const sender = document.createElement('span');
    sender.className = 'sender';
    sender.textContent = origem === 'usuario' ? 'SENHOR:' : origem === 'jarvis' ? 'JARVIS:' : 'SYS:';

    const spanTexto = document.createElement('span');
    spanTexto.className = 'text';
    spanTexto.textContent = texto;

    div.appendChild(sender);
    div.appendChild(spanTexto);

    chatFeed.appendChild(div);
    chatFeed.scrollTop = chatFeed.scrollHeight;
  }

  chatForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const texto = chatInput.value.trim();
    if (!texto) return;

    chatInput.value = '';
    enviarMensagemWS('texto', texto);
  });

  function enviarMensagemWS(tipo, dados) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ tipo, dados }));
    }
  }

  function aplicarModoJanelaCSS(modo) {
    document.body.classList.remove('modo-widget', 'modo-compacto', 'modo-tela-cheia');
    if (modo === 'widget' || modo === 'modo_widget') {
      document.body.classList.add('modo-widget');
    } else if (modo === 'compacto' || modo === 'modo_compacto') {
      document.body.classList.add('modo-compacto');
    } else if (modo === 'tela_cheia' || modo === 'modo_tela_cheia') {
      document.body.classList.add('modo-tela-cheia');
    }
    setTimeout(() => orbe.redimensionar(), 50);
  }

  // Controles de janela
  btnModoWidget.addEventListener('click', () => {
    aplicarModoJanelaCSS('widget');
    enviarMensagemWS('comando_janela', { acao: 'modo_widget' });
  });

  btnModoCompacto.addEventListener('click', () => {
    aplicarModoJanelaCSS('compacto');
    enviarMensagemWS('comando_janela', { acao: 'modo_compacto' });
  });

  btnModoTelaCheia.addEventListener('click', () => {
    aplicarModoJanelaCSS('tela_cheia');
    enviarMensagemWS('comando_janela', { acao: 'modo_tela_cheia' });
  });

  // Conectar WebSocket
  conectarWS();
});
