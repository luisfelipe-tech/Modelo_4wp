/**
 * orbe.js - Motor de renderização da Orbe do J.A.R.V.I.S. em Canvas 2D.
 * Totalmente offline, estritamente na paleta laranja (20° a 35°), sem vermelho.
 * Efeitos: Esfera de partículas 3D, deformação orgânica por ruído, anéis orbitais,
 * núcleo luminoso e reatividade aos estados e volumes de áudio.
 */

class OrbeJarvis {
  constructor(canvasId) {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas.getContext('2d');
    
    // Paleta estrita de laranja / âmbar (matiz 20° a 35°)
    this.matiz = 28; // Padrão laranja âmbar
    
    // Estado atual e alvo para interpolação suave (lerp)
    this.estado = 'espera';
    this.estadoAlvo = 'espera';
    this.faseOrbitaEscuta = 0;
    
    // Níveis de áudio recebidos via telemetria (0.0 a 1.0)
    this.nivelMic = 0.0;
    this.nivelMicSmooth = 0.0;
    this.nivelTTS = 0.0;
    this.nivelTTSSmooth = 0.0;

    // Dimensões do viewport
    this.largura = 0;
    this.altura = 0;
    this.raioBase = 120;
    
    // Parâmetros dinâmicos da orbe (interpolados)
    this.params = {
      escala: 1.0,
      brilho: 0.7,
      velocidadeRotacao: 0.005,
      deformacao: 0.12,
      velocidadeAneis: 0.015,
      cadeadoAtivo: 0.0, // 0 = desligado, 1 = cadeado de autenticação fechado
      corL: 50, // Luminosidade HSL
    };

    // Alvos para interpolação
    this.alvos = { ...this.params };

    // Taxa de quadros medida em tempo real
    this.fpsMedido = 30;

    // Configuração de partículas
    this.totalParticulas = 900;
    this.particulas = [];
    this.tempo = 0;
    this.rotacaoX = 0;
    this.rotacaoY = 0;

    // Anéis orbitais
    this.aneis = [
      { raio: 1.45, inclinacaoX: 0.35, inclinacaoZ: 0.2, angulo: 0, vel: 0.008, tracejado: false },
      { raio: 1.65, inclinacaoX: -0.65, inclinacaoZ: 0.5, angulo: 0, vel: -0.012, tracejado: true },
      { raio: 1.85, inclinacaoX: 0.85, inclinacaoZ: -0.3, angulo: 0, vel: 0.005, tracejado: false },
    ];

    this.animando = true;
    this.ultimoFrameTs = performance.now();

    // Interatividade ao passar cursor sobre a orbe
    this.hoverAtivo = false;
    this.hoverFator = 0.0;

    // Desempenho adaptativo
    this.cpuAtual = 0;         // % de CPU informada pelo servidor
    this.INTERVALO_MIN = 1000 / 30; // Limite de 30 fps (~33 ms)

    this.inicializar();
  }

  /** Recebe a % de CPU do servidor e ajusta a qualidade da renderização. */
  definirCPU(pct) {
    this.cpuAtual = pct || 0;
  }

  inicializar() {
    this.redimensionar();
    window.addEventListener('resize', () => this.redimensionar());

    // Gerar pontos da esfera usando espiral de Fibonacci para distribuição uniforme
    this.particulas = [];
    const phi = Math.PI * (3 - Math.sqrt(5)); // golden ratio angle

    for (let i = 0; i < this.totalParticulas; i++) {
      const y = 1 - (i / (this.totalParticulas - 1)) * 2; // y vai de 1 a -1
      const raioNoY = Math.sqrt(1 - y * y);
      const theta = phi * i;

      const x = Math.cos(theta) * raioNoY;
      const z = Math.sin(theta) * raioNoY;

      this.particulas.push({
        origX: x, origY: y, origZ: z,
        x: x, y: y, z: z,
        tam: Math.random() * 1.5 + 0.8,
        offsetFase: Math.random() * Math.PI * 2,
        velocidadePulsar: Math.random() * 0.02 + 0.01,
      });
    }

    // Interatividade do cursor sobre o canvas da orbe
    this.canvas.addEventListener('mouseenter', () => {
      this.hoverAtivo = true;
    });
    this.canvas.addEventListener('mouseleave', () => {
      this.hoverAtivo = false;
    });

    // Otimização: pausar se a aba estiver oculta
    document.addEventListener('visibilitychange', () => {
      this.animando = !document.hidden;
      if (this.animando) {
        this.ultimoFrameTs = performance.now();
        requestAnimationFrame((ts) => this.loop(ts));
      }
    });

    requestAnimationFrame((ts) => this.loop(ts));
  }

  redimensionar() {
    const retangulo = this.canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    this.largura = retangulo.width;
    this.altura = retangulo.height;

    this.canvas.width = this.largura * dpr;
    this.canvas.height = this.altura * dpr;
    // Atribuir canvas.width limpa a transformação; usar setTransform evita
    // multiplicar o devicePixelRatio a cada resize/DPR change.
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Ajusta o raio base da orbe conforme o tamanho do canvas
    const menorLado = Math.min(this.largura, this.altura);
    this.raioBase = Math.max(70, Math.min(160, menorLado * 0.28));
  }

  definirMatiz(graus) {
    // Garante que o matiz fique na faixa de laranja/âmbar (20° a 35°)
    this.matiz = Math.max(20, Math.min(35, graus));
  }

  definirEstado(novoEstado) {
    this.estado = novoEstado;
    this.estadoAlvo = novoEstado;

    // Configura os alvos de interpolação baseados no estado
    switch (novoEstado) {
      case 'repouso':
      case 'espera':
        this.alvos.escala = 1.0;
        this.alvos.brilho = 0.65;
        this.alvos.velocidadeRotacao = 0.005;
        this.alvos.deformacao = 0.08;
        this.alvos.velocidadeAneis = 0.01;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 50;
        break;

      case 'ativacao':
        this.alvos.escala = 1.15;
        this.alvos.brilho = 1.0;
        this.alvos.velocidadeRotacao = 0.02;
        this.alvos.deformacao = 0.25;
        this.alvos.velocidadeAneis = 0.035;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 62;
        break;

      case 'escuta':
      case 'ouvindo':
        this.alvos.escala = 1.08;
        this.alvos.brilho = 0.85;
        this.alvos.velocidadeRotacao = 0.008;
        this.alvos.deformacao = 0.35; // Alta deformação orgânica com áudio
        this.alvos.velocidadeAneis = 0.018;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 55;
        break;

      case 'transcricao':
      case 'transcrevendo':
        this.alvos.escala = 1.04;
        this.alvos.brilho = 0.9;
        this.alvos.velocidadeRotacao = 0.016;
        this.alvos.deformacao = 0.15;
        this.alvos.velocidadeAneis = 0.035;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 57;
        break;

      case 'autenticando':
      case 'aguardando_senha':
        this.alvos.escala = 0.95;
        this.alvos.brilho = 0.9;
        this.alvos.velocidadeRotacao = 0.004;
        this.alvos.deformacao = 0.05; // Movimento contido
        this.alvos.velocidadeAneis = 0.02;
        this.alvos.cadeadoAtivo = 1.0; // Anel fechado visual
        this.alvos.corL = 58;
        break;

      case 'processamento':
      case 'pensando':
        this.alvos.escala = 1.02;
        this.alvos.brilho = 0.95;
        this.alvos.velocidadeRotacao = 0.025;
        this.alvos.deformacao = 0.18;
        this.alvos.velocidadeAneis = 0.06; // Anéis velozes girando em sentidos opostos
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 56;
        break;

      case 'execucao':
      case 'executando':
        this.alvos.escala = 1.09;
        this.alvos.brilho = 0.98;
        this.alvos.velocidadeRotacao = 0.02;
        this.alvos.deformacao = 0.22;
        this.alvos.velocidadeAneis = 0.045;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 60;
        break;

      case 'fala':
      case 'falando':
        this.alvos.escala = 1.1;
        this.alvos.brilho = 0.9;
        this.alvos.velocidadeRotacao = 0.012;
        this.alvos.deformacao = 0.28;
        this.alvos.velocidadeAneis = 0.022;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 58;
        break;

      case 'aguardando_decisao':
        this.alvos.escala = 1.05;
        this.alvos.brilho = 0.85;
        this.alvos.velocidadeRotacao = 0.007;
        this.alvos.deformacao = 0.12;
        this.alvos.velocidadeAneis = 0.015;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 52;
        break;

      case 'mudo':
      case 'bloqueado':
        // Brasa escura, movimento lento em laranja escuro (sem vermelho!)
        this.alvos.escala = 0.85;
        this.alvos.brilho = 0.35;
        this.alvos.velocidadeRotacao = 0.002;
        this.alvos.deformacao = 0.03;
        this.alvos.velocidadeAneis = 0.003;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 26; // Bem escuro mas estritamente no matiz laranja
        break;

      case 'alerta':
      case 'erro':
        // Oscilação curta para âmbar claro (34°)
        this.alvos.escala = 1.12;
        this.alvos.brilho = 1.0;
        this.alvos.velocidadeRotacao = 0.015;
        this.alvos.deformacao = 0.22;
        this.alvos.velocidadeAneis = 0.03;
        this.alvos.cadeadoAtivo = 0.0;
        this.alvos.corL = 65;
        break;
    }
  }

  atualizarNiveisAudio(mic, tts) {
    this.nivelMic = Math.max(0.0, Math.min(1.0, mic));
    this.nivelTTS = Math.max(0.0, Math.min(1.0, tts));
  }

  // Interpolação linear suave (lerp)
  lerp(a, b, t) {
    return a + (b - a) * t;
  }

  atualizarParametros() {
    const fator = 0.08; // Suavização de transição
    this.params.escala = this.lerp(this.params.escala, this.alvos.escala, fator);
    this.params.brilho = this.lerp(this.params.brilho, this.alvos.brilho, fator);
    this.params.velocidadeRotacao = this.lerp(this.params.velocidadeRotacao, this.alvos.velocidadeRotacao, fator);
    this.params.deformacao = this.lerp(this.params.deformacao, this.alvos.deformacao, fator);
    this.params.velocidadeAneis = this.lerp(this.params.velocidadeAneis, this.alvos.velocidadeAneis, fator);
    this.params.cadeadoAtivo = this.lerp(this.params.cadeadoAtivo, this.alvos.cadeadoAtivo, fator);
    this.params.corL = this.lerp(this.params.corL, this.alvos.corL, fator);

    // Suavizar áudio
    this.nivelMicSmooth = this.lerp(this.nivelMicSmooth, this.nivelMic, 0.25);
    this.nivelTTSSmooth = this.lerp(this.nivelTTSSmooth, this.nivelTTS, 0.25);

    // Efeito de interação ao passar cursor sobre o orbe (Requisito 3)
    const alvoHover = this.hoverAtivo ? 1.0 : 0.0;
    this.hoverFator = this.lerp(this.hoverFator, alvoHover, 0.1);
    if (this.hoverFator > 0.005) {
      this.params.escala += 0.08 * this.hoverFator;
      this.params.brilho = Math.min(1.0, this.params.brilho + 0.25 * this.hoverFator);
      this.params.deformacao += 0.07 * this.hoverFator;
      this.params.velocidadeRotacao += 0.008 * this.hoverFator;
      this.params.corL = Math.min(68, this.params.corL + 5 * this.hoverFator);
    }
  }

  loop(ts) {
    if (!this.animando) return;

    // Limite de 30 fps: ignora frames mais rápidos que ~33ms
    const delta = ts - this.ultimoFrameTs;
    if (delta < this.INTERVALO_MIN) {
      requestAnimationFrame((t) => this.loop(t));
      return;
    }
    if (delta > 0 && delta < 500) {
      const instantFps = 1000 / delta;
      this.fpsMedido = this.fpsMedido * 0.92 + instantFps * 0.08;
    }
    this.ultimoFrameTs = ts;

    this.tempo += 0.016;
    this.atualizarParametros();

    this.ctx.clearRect(0, 0, this.largura, this.altura);

    const centroX = this.largura / 2;
    const centroY = this.altura / 2;

    // Respiração orgânica irregular
    const respiracao = Math.sin(this.tempo * 1.2) * 0.04 + Math.sin(this.tempo * 0.45) * 0.02;
    const falando = this.estado === 'falando' || this.estado === 'fala';
    const pulsoFala = falando ? 0.035 * (0.5 + 0.5 * Math.sin(this.tempo * 9)) : 0;
    const audioReacao = (this.nivelMicSmooth * 0.4) + (this.nivelTTSSmooth * 0.5);
    const raioEfetivo = this.raioBase * (this.params.escala + respiracao + audioReacao + pulsoFala);

    // 1. Desenhar Núcleo Luminoso Central com Glow
    this.desenharNucleo(centroX, centroY, raioEfetivo);

    // 2. Atualizar rotação da esfera
    this.rotacaoX += this.params.velocidadeRotacao * 0.7;
    this.rotacaoY += this.params.velocidadeRotacao;

    // 3. Desenhar Partículas 3D
    this.desenharParticulas(centroX, centroY, raioEfetivo);

    // 4. Desenhar Anéis Orbitais
    this.desenharAneis(centroX, centroY, raioEfetivo);

    if (this.estado === 'ouvindo' || this.estado === 'escuta') {
      this.desenharOrbitaEscuta(centroX, centroY, raioEfetivo);
    }

    // 5. Se o cadeado de autenticação estiver ativo, desenhar anel de proteção
    if (this.params.cadeadoAtivo > 0.02) {
      this.desenharCadeadoVisual(centroX, centroY, raioEfetivo);
    }

    requestAnimationFrame((t) => this.loop(t));
  }

  desenharNucleo(cx, cy, raio) {
    const raioGlow = raio * 1.5;
    const grad = this.ctx.createRadialGradient(cx, cy, raio * 0.15, cx, cy, raioGlow);
    const h = this.matiz;
    const l = this.params.corL;

    grad.addColorStop(0, `hsla(${h + 4}, 100%, ${Math.min(92, l + 30)}%, ${0.9 * this.params.brilho})`);
    grad.addColorStop(0.35, `hsla(${h}, 100%, ${l}%, ${0.45 * this.params.brilho})`);
    grad.addColorStop(0.75, `hsla(${Math.max(20, h - 3)}, 100%, ${Math.max(20, l - 15)}%, ${0.15 * this.params.brilho})`);
    grad.addColorStop(1, `hsla(${h}, 100%, 20%, 0)`);

    this.ctx.fillStyle = grad;
    this.ctx.beginPath();
    this.ctx.arc(cx, cy, raioGlow, 0, Math.PI * 2);
    this.ctx.fill();
  }

  desenharParticulas(cx, cy, raio) {
    const cosX = Math.cos(this.rotacaoX);
    const sinX = Math.sin(this.rotacaoX);
    const cosY = Math.cos(this.rotacaoY);
    const sinY = Math.sin(this.rotacaoY);

    const deformBase = this.params.deformacao;
    const audioFator = (this.nivelMicSmooth + this.nivelTTSSmooth) * 0.8;
    const h = this.matiz;
    const l = this.params.corL;

    // Ordenar partículas por Z para profundidade (opcional para performance leve)
    // Qualidade adaptativa: reduz partículas renderizadas conforme a CPU
    const limiteParticulas = this.cpuAtual > 70
      ? Math.floor(this.particulas.length * 0.4)
      : this.cpuAtual > 50
        ? Math.floor(this.particulas.length * 0.7)
        : this.particulas.length;

    for (let i = 0; i < limiteParticulas; i++) {
      const p = this.particulas[i];

      // Ruído procedural trigonométrico rápido para deformação da superfície
      const onda1 = Math.sin(this.tempo * 2.5 + p.offsetFase);
      const onda2 = Math.cos(this.tempo * 1.8 + p.origX * 4);
      const deslocamento = 1.0 + (onda1 * 0.5 + onda2 * 0.5) * (deformBase + audioFator);

      // Coordenadas esféricas com deformação
      const px = p.origX * deslocamento;
      const py = p.origY * deslocamento;
      const pz = p.origZ * deslocamento;

      // Rotação Y
      const x1 = px * cosY - pz * sinY;
      const z1 = px * sinY + pz * cosY;

      // Rotação X
      const y2 = py * cosX - z1 * sinX;
      const z2 = py * sinX + z1 * cosX;

      // Projeção 3D para 2D simples
      const escala3D = 1.0 / (2.2 - z2 * 0.4);
      const projX = cx + x1 * raio * escala3D;
      const projY = cy + y2 * raio * escala3D;

      // Alpha baseado na proximidade Z
      const alpha = Math.max(0.08, Math.min(1.0, (z2 + 1.2) * 0.5 * this.params.brilho));
      const raioP = p.tam * escala3D * (1.0 + (z2 > 0 ? 0.4 : 0));

      // Trilhas discretas dão sensação de volume e movimento sem exigir WebGL.
      if (z2 > 0.72 && i % 9 === 0) {
        this.ctx.beginPath();
        this.ctx.arc(projX, projY, raioP * (2.2 + audioFator), 0, Math.PI * 2);
        this.ctx.strokeStyle = `hsla(${h + 8}, 100%, ${Math.min(90, l + 24)}%, ${alpha * 0.28})`;
        this.ctx.lineWidth = 0.7;
        this.ctx.stroke();
      }
      this.ctx.fillStyle = `hsla(${h}, 100%, ${l + (z2 > 0 ? 10 : -10)}%, ${alpha})`;
      this.ctx.beginPath();
      this.ctx.arc(projX, projY, raioP, 0, Math.PI * 2);
      this.ctx.fill();
    }
  }

  desenharAneis(cx, cy, raio) {
    const h = this.matiz;
    const l = this.params.corL;

    for (let i = 0; i < this.aneis.length; i++) {
      const anel = this.aneis[i];
      anel.angulo += anel.vel * (this.params.velocidadeAneis / 0.015);

      this.ctx.save();
      this.ctx.translate(cx, cy);
      this.ctx.rotate(anel.inclinacaoZ + Math.sin(this.tempo * 0.5 + i) * 0.05);
      this.ctx.scale(1.0, Math.cos(anel.inclinacaoX));

      this.ctx.beginPath();
      this.ctx.arc(0, 0, raio * anel.raio, 0, Math.PI * 2);
      this.ctx.lineWidth = 1.2;

      if (anel.tracejado) {
        this.ctx.setLineDash([12, 8]);
      } else {
        this.ctx.setLineDash([]);
      }

      this.ctx.strokeStyle = `hsla(${h}, 95%, ${l}%, ${0.45 * this.params.brilho})`;
      this.ctx.stroke();

      // Ponto orbital guia no anel
      const px = Math.cos(anel.angulo) * (raio * anel.raio);
      const py = Math.sin(anel.angulo) * (raio * anel.raio);
      this.ctx.fillStyle = `hsla(${h + 3}, 100%, ${l + 15}%, ${0.9 * this.params.brilho})`;
      this.ctx.beginPath();
      this.ctx.arc(px, py, 2.5, 0, Math.PI * 2);
      this.ctx.fill();

      this.ctx.restore();
    }
  }

  desenharCadeadoVisual(cx, cy, raio) {
    // Anel extra fechado e segmentado em volta da orbe (Modo Autenticação)
    const h = this.matiz;
    const opacidade = this.params.cadeadoAtivo;
    const raioCadeado = raio * 1.32;
    const segmentos = 8;
    const step = (Math.PI * 2) / segmentos;

    this.ctx.save();
    this.ctx.translate(cx, cy);
    this.ctx.rotate(this.tempo * 0.8);

    for (let s = 0; s < segmentos; s++) {
      const startAngle = s * step + 0.1;
      const endAngle = (s + 1) * step - 0.1;

      this.ctx.beginPath();
      this.ctx.arc(0, 0, raioCadeado, startAngle, endAngle);
      this.ctx.lineWidth = 2.5;
      this.ctx.strokeStyle = `hsla(${h + 5}, 100%, 65%, ${opacidade * 0.85})`;
      this.ctx.stroke();
    }

    this.ctx.restore();
  }

  desenharOrbitaEscuta(cx, cy, raio) {
    // Um ponto luminoso percorre uma elipse inclinada em 3D. A velocidade
    // passa suavemente por zero e inverte o sentido, como um indicador vivo.
    const velocidade = 0.045 * Math.tanh(Math.sin(this.tempo * 0.55) * 7);
    this.faseOrbitaEscuta += velocidade;
    const inclinacao = 0.72 + Math.sin(this.tempo * 0.31) * 0.2;
    const rx = raio * 1.78;
    const ry = raio * 0.68;
    const rotacao = Math.sin(this.tempo * 0.13) * 0.48;

    this.ctx.save();
    this.ctx.translate(cx, cy);
    this.ctx.rotate(rotacao);
    this.ctx.beginPath();
    this.ctx.ellipse(0, 0, rx, ry * inclinacao, 0, 0, Math.PI * 2);
    this.ctx.strokeStyle = `hsla(${this.matiz}, 95%, ${this.params.corL + 12}%, 0.22)`;
    this.ctx.lineWidth = 1.2;
    this.ctx.stroke();

    const fase = this.faseOrbitaEscuta;
    const x = Math.cos(fase) * rx;
    const y = Math.sin(fase) * ry * inclinacao;
    const profundidade = Math.sin(fase);
    const tamanho = 3.2 + (profundidade + 1) * 1.5;
    const alpha = 0.55 + (profundidade + 1) * 0.2;
    const halo = this.ctx.createRadialGradient(x, y, 0, x, y, tamanho * 3.2);
    halo.addColorStop(0, `hsla(${this.matiz + 5}, 100%, 82%, ${alpha})`);
    halo.addColorStop(1, `hsla(${this.matiz}, 100%, 58%, 0)`);
    this.ctx.fillStyle = halo;
    this.ctx.beginPath();
    this.ctx.arc(x, y, tamanho * 3.2, 0, Math.PI * 2);
    this.ctx.fill();
    this.ctx.fillStyle = `hsla(${this.matiz + 5}, 100%, 88%, ${alpha})`;
    this.ctx.beginPath();
    this.ctx.arc(x, y, tamanho, 0, Math.PI * 2);
    this.ctx.fill();
    this.ctx.restore();
  }
}
