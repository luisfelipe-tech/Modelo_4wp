import * as THREE from "./three.module.js";

  'use strict';
  const TAU = Math.PI * 2;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const random = (a, b) => a + Math.random() * (b - a);
  // ETAPA 15 — nove estados visuais independentes. Cada um altera velocidade, brilho, pulsação,
  // varredura, fluxo de partículas e matiz. Parâmetros são interpolados (transição suave).
  const STATES = {
    standby:    { label: 'STANDBY',     speed: .22, glow: .72, pulse: .10, scan: .35, flow: .60, fast: 0, tint: 0xff8a1f, mix: 0 },
    listening:  { label: 'ESCUTANDO',   speed: .42, glow: 1.00, pulse: .18, scan: .60, flow: 1.0, fast: 0, tint: 0xffc766, mix: .35 },
    thinking:   { label: 'PENSANDO',    speed: 1.05, glow: 1.22, pulse: .34, scan: 1.1, flow: 1.4, fast: 1, tint: 0xffd9a0, mix: .30 },
    processing: { label: 'PROCESSANDO', speed: 1.35, glow: 1.30, pulse: .42, scan: 1.8, flow: 2.2, fast: 1, tint: 0xffb347, mix: .40 },
    searching:  { label: 'PESQUISANDO', speed: .80, glow: 1.15, pulse: .22, scan: 2.4, flow: 1.8, fast: 0, tint: 0xfff0c8, mix: .55 },
    executing:  { label: 'EXECUTANDO',  speed: 1.10, glow: 1.25, pulse: .50, scan: 1.4, flow: 2.6, fast: 1, tint: 0xff6a1a, mix: .55 },
    speaking:   { label: 'FALANDO',     speed: .58, glow: 1.12, pulse: .26, scan: .70, flow: 1.1, fast: 0, tint: 0xffa52e, mix: .25 },
    done:       { label: 'CONCLUÍDO',   speed: .30, glow: 1.35, pulse: .12, scan: .40, flow: .80, fast: 0, tint: 0xffffe0, mix: .70 },
    error:      { label: 'ERRO',        speed: .15, glow: .90, pulse: .60, scan: .20, flow: .40, fast: 0, tint: 0xff2a1a, mix: .85 }
  };
  const ALIAS = { idle: 'standby', ocioso: 'standby' };

  function createOrb(container, options = {}) {
    const quality = clamp(options.quality ?? .8, .25, 1);
    const maxDpr = options.maxDpr ?? 1.5;
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, .1, 100);
    camera.position.set(0, 0, 7.4);

    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: quality >= .7, powerPreference: 'low-power' });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, maxDpr));
    renderer.setClearColor(0x000000, 0);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.replaceChildren(renderer.domElement);

    const world = new THREE.Group();
    scene.add(world);
    const coreGroup = new THREE.Group();
    world.add(coreGroup);

    const gold = new THREE.MeshBasicMaterial({ color: 0xffa52e, transparent: true, opacity: .58, blending: THREE.AdditiveBlending, depthWrite: false });
    const bright = new THREE.MeshBasicMaterial({ color: 0xffd58a, transparent: true, opacity: .9, blending: THREE.AdditiveBlending, depthWrite: false });
    const dim = new THREE.MeshBasicMaterial({ color: 0xff7818, transparent: true, opacity: .34, blending: THREE.AdditiveBlending, depthWrite: false, wireframe: true });

    // Camadas esféricas: wireframe técnico, pontos e núcleo luminoso.
    const shell = new THREE.Mesh(new THREE.IcosahedronGeometry(1.48, 2), dim.clone());
    shell.material.opacity = .105; // A malha triangular deixa de dominar a composição.
    coreGroup.add(shell);
    const innerShell = new THREE.Mesh(new THREE.IcosahedronGeometry(1.13, 1), new THREE.MeshBasicMaterial({ color: 0xffa12b, wireframe: true, transparent: true, opacity: .075, blending: THREE.AdditiveBlending, depthWrite: false }));
    coreGroup.add(innerShell);

    function makeParticles(count, radiusMin, radiusMax, size, color, opacity) {
      const positions = new Float32Array(count * 3);
      for (let i = 0; i < count; i++) {
        const z = random(-1, 1), a = random(0, TAU), r = Math.sqrt(1 - z * z) * random(radiusMin, radiusMax);
        positions[i * 3] = Math.cos(a) * r;
        positions[i * 3 + 1] = z * r;
        positions[i * 3 + 2] = Math.sin(a) * r;
      }
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      const material = new THREE.PointsMaterial({ color, size, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false, sizeAttenuation: true });
      const points = new THREE.Points(geometry, material);
      coreGroup.add(points);
      return points;
    }
    const particleCount = Math.round(quality * 2700);
    const stars = makeParticles(particleCount, 1.05, 1.57, .018, 0xffb347, .86);
    const innerPoints = makeParticles(Math.round(particleCount * .42), .42, 1.02, .012, 0xffe0a0, .72);

    // Anéis independentes em planos inclinados, como as varreduras do holograma.
    const rings = [];
    const ringSpecs = [
      [1.70, 1.02, .07, .32], [1.52, .72, -.28, -.24],
      [1.28, .42, .52, .48], [1.83, .30, -.62, .18],
      [.92, .22, .88, -.42], [1.40, .13, -.95, .32]
    ];
    ringSpecs.forEach((spec, i) => {
      const [radius, tube, rx, rz] = spec;
      const geometry = new THREE.TorusGeometry(radius, i < 2 ? .008 : .005, 5, 180);
      const material = new THREE.MeshBasicMaterial({ color: i % 2 ? 0xffc36b : 0xff8b20, transparent: true, opacity: i % 2 ? .62 : .4, blending: THREE.AdditiveBlending, depthWrite: false });
      const ring = new THREE.Mesh(geometry, material);
      ring.rotation.set(rx, random(-.4, .4), rz);
      ring.userData.spin = (i % 2 ? -1 : 1) * random(.08, .22);
      rings.push(ring); coreGroup.add(ring);
    });

    // Arcos quebrados e linhas de circuito na superfície da esfera.
    const arcGroup = new THREE.Group();
    coreGroup.add(arcGroup);
    const arcMaterial = new THREE.LineBasicMaterial({ color: 0xffa43b, transparent: true, opacity: .48, blending: THREE.AdditiveBlending, depthWrite: false });
    const arcCount = Math.round(quality * 118);
    for (let i = 0; i < arcCount; i++) {
      const points = [];
      const theta = random(0, TAU), phi = random(.15, Math.PI - .15);
      const length = random(.08, .58), steps = Math.max(3, Math.round(length * 34));
      const radius = random(1.22, 1.51);
      for (let j = 0; j <= steps; j++) {
        const t = j / steps, p = phi + (t - .5) * length;
        const a = theta + (t - .5) * length * random(.2, .55);
        points.push(new THREE.Vector3(radius * Math.sin(p) * Math.cos(a), radius * Math.cos(p), radius * Math.sin(p) * Math.sin(a)));
      }
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), arcMaterial);
      arcGroup.add(line);
    }

    // NÚCLEO RECONSTRUÍDO — sem esfera sólida pulsante.
    // O centro passa a ser um mecanismo de anéis, íris, segmentos e filamentos luminosos.
    const coreMechanism = new THREE.Group();
    coreGroup.add(coreMechanism);
    const coreRings = [];
    const coreRingSpecs = [
      [.16, .0045, 0xfff0c5], [.235, .005, 0xffc36b], [.315, .004, 0xffe0a0],
      [.405, .0045, 0xffa43b], [.515, .0035, 0xffd18a], [.625, .003, 0xff9b2e]
    ];
    coreRingSpecs.forEach((spec, i) => {
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(spec[0], spec[1], 5, 128),
        new THREE.MeshBasicMaterial({ color: spec[2], transparent: true, opacity: i % 2 ? .78 : .58, blending: THREE.AdditiveBlending, depthWrite: false })
      );
      ring.rotation.set(random(-1.1, 1.1), random(-1.1, 1.1), random(0, TAU));
      ring.userData.spinX = random(.12, .42) * (Math.random() < .5 ? -1 : 1);
      ring.userData.spinY = random(.12, .38) * (Math.random() < .5 ? -1 : 1);
      coreMechanism.add(ring); coreRings.push(ring);
    });

    // ETAPA 8 — íris sem raios: substitui os segmentos radiais por módulos tangenciais.
    // A região central fica mais limpa e mecânica, sem o efeito de estrela/raios luminosos.
    const irisGroup = new THREE.Group();
    coreMechanism.add(irisGroup);
    const irisModules = [];
    for (let i = 0; i < 16; i++) {
      const a = i / 16 * TAU;
      const radius = .315 + (i % 4) * .012;
      const module = new THREE.Group();
      module.position.set(Math.cos(a) * radius, Math.sin(a) * radius, random(-.035, .035));
      module.rotation.z = a + Math.PI / 2;
      const body = new THREE.Mesh(
        new THREE.BoxGeometry(i % 4 === 0 ? .105 : .072, .018, .012),
        new THREE.MeshBasicMaterial({
          color: i % 4 === 0 ? 0xffe2a0 : 0xffa43b,
          transparent: true, opacity: i % 4 === 0 ? .72 : .48,
          blending: THREE.AdditiveBlending, depthWrite: false
        })
      );
      module.add(body);
      const contact = new THREE.Mesh(
        new THREE.CircleGeometry(.012, 10),
        new THREE.MeshBasicMaterial({ color: 0xffffd2, transparent: true, opacity: .78, blending: THREE.AdditiveBlending, depthWrite: false })
      );
      contact.position.set(.038, 0, .012);
      module.add(contact);
      irisGroup.add(module);
      irisModules.push(module);
    }

    // Arcos incompletos concêntricos no miolo: evitam a aparência de uma bola lisa.
    const innerArcGroup = new THREE.Group();
    coreMechanism.add(innerArcGroup);
    for (let i = 0; i < 34; i++) {
      const radius = random(.34, .72);
      const start = random(0, TAU);
      const span = random(.12, .72);
      const pts = [];
      const steps = 9;
      for (let j = 0; j <= steps; j++) {
        const a = start + span * j / steps;
        pts.push(new THREE.Vector3(Math.cos(a) * radius, Math.sin(a) * radius, random(-.055, .055)));
      }
      const line = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(pts),
        new THREE.LineBasicMaterial({ color: i % 5 === 0 ? 0xffedbd : 0xff9d32, transparent: true, opacity: random(.28, .78), blending: THREE.AdditiveBlending, depthWrite: false })
      );
      innerArcGroup.add(line);
    }

    // Microcomponentes e pontos de energia distribuídos em órbitas internas.
    const coreNodePositions = [];
    const coreBlockGroup = new THREE.Group();
    coreMechanism.add(coreBlockGroup);
    for (let i = 0; i < 54; i++) {
      const a = i / 54 * TAU + random(-.035, .035);
      const r = random(.34, .78);
      const z = random(-.12, .12);
      const node = new THREE.Mesh(
        new THREE.BoxGeometry(random(.012, .026), random(.012, .055), .012),
        i % 6 === 0 ? bright : gold
      );
      node.position.set(Math.cos(a) * r, Math.sin(a) * r, z);
      node.rotation.z = a + Math.PI / 2;
      coreBlockGroup.add(node);
      if (i % 2 === 0) coreNodePositions.push(node.position.x, node.position.y, node.position.z);
    }
    const coreNodeGeometry = new THREE.BufferGeometry();
    coreNodeGeometry.setAttribute('position', new THREE.Float32BufferAttribute(coreNodePositions, 3));
    const coreNodes = new THREE.Points(coreNodeGeometry, new THREE.PointsMaterial({ color: 0xffedc1, size: .022, transparent: true, opacity: .95, blending: THREE.AdditiveBlending, depthWrite: false }));
    coreMechanism.add(coreNodes);

    // O ponto central é apenas um emissor minúsculo de luz, não uma esfera volumosa.
    const core = new THREE.Mesh(
      new THREE.SphereGeometry(.035, 16, 12),
      new THREE.MeshBasicMaterial({ color: 0xfff3d4, transparent: true, opacity: .92, blending: THREE.AdditiveBlending, depthWrite: false })
    );
    coreMechanism.add(core);
    const halo = new THREE.Mesh(
      new THREE.SphereGeometry(.105, 20, 16),
      new THREE.MeshBasicMaterial({ color: 0xffa12b, transparent: true, opacity: .075, blending: THREE.AdditiveBlending, side: THREE.BackSide, depthWrite: false })
    );
    coreMechanism.add(halo);

    // Pequenos marcadores orbitais ajudam a dar escala e leitura de profundidade.
    const markerGroup = new THREE.Group();
    coreGroup.add(markerGroup);
    for (let i = 0; i < 28; i++) {
      const a = i / 28 * TAU;
      const marker = new THREE.Mesh(new THREE.BoxGeometry(.025, .025, .025), i % 4 === 0 ? bright : gold);
      marker.position.set(Math.cos(a) * 1.68, Math.sin(a) * 1.68, random(-.12, .12));
      marker.rotation.z = a;
      markerGroup.add(marker);
    }

    // ETAPA 2 — arquitetura holográfica: arcos segmentados, trilhas e marcas radiais.
    // As geometrias são estáticas; somente os grupos giram, reduzindo o custo por frame.
    const architectureGroup = new THREE.Group();
    coreGroup.add(architectureGroup);

    function addSegmentedRing(radius, segments, gap, tubeColor, tiltX, tiltY) {
      const positions = [];
      for (let i = 0; i < segments; i++) {
        const start = (i / segments) * TAU + gap * .5;
        const end = ((i + 1) / segments) * TAU - gap * .5;
        const steps = Math.max(5, Math.ceil((end - start) * 18));
        for (let j = 0; j < steps; j++) {
          const a = start + (end - start) * j / steps;
          const b = start + (end - start) * (j + 1) / steps;
          positions.push(radius * Math.cos(a), radius * Math.sin(a), 0,
                         radius * Math.cos(b), radius * Math.sin(b), 0);
        }
      }
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
      const material = new THREE.LineBasicMaterial({ color: tubeColor, transparent: true, opacity: .68, blending: THREE.AdditiveBlending, depthWrite: false });
      const group = new THREE.Group();
      group.add(new THREE.LineSegments(geometry, material));
      group.rotation.set(tiltX, tiltY, random(0, TAU));
      group.userData.spin = random(.035, .12) * (Math.random() < .5 ? -1 : 1);
      architectureGroup.add(group);
      return group;
    }

    const segmentedRings = [
      addSegmentedRing(1.94, 42, .055, 0xff9b2e, 1.12, .18),
      addSegmentedRing(1.78, 30, .09, 0xffd18a, .38, 1.02),
      addSegmentedRing(1.34, 26, .12, 0xff8b20, 1.42, -.48),
      addSegmentedRing(.72, 18, .16, 0xffdca0, .82, .35)
    ];

    // Marcas técnicas distribuídas ao redor do equador externo.
    const tickPositions = [];
    for (let i = 0; i < 144; i++) {
      const a = i / 144 * TAU;
      const major = i % 6 === 0;
      const r1 = major ? 1.84 : 1.89;
      const r2 = 1.99;
      tickPositions.push(Math.cos(a) * r1, Math.sin(a) * r1, 0,
                         Math.cos(a) * r2, Math.sin(a) * r2, 0);
    }
    const tickGeometry = new THREE.BufferGeometry();
    tickGeometry.setAttribute('position', new THREE.Float32BufferAttribute(tickPositions, 3));
    const tickMarks = new THREE.LineSegments(tickGeometry, new THREE.LineBasicMaterial({ color: 0xffc16b, transparent: true, opacity: .58, blending: THREE.AdditiveBlending, depthWrite: false }));
    tickMarks.rotation.set(1.18, .26, .12);
    architectureGroup.add(tickMarks);

    // Trilhas de circuito curtas sobre a superfície: segmentos angulares e nós luminosos.
    const circuitPositions = [];
    const nodePositions = [];
    for (let i = 0; i < Math.round(quality * 165); i++) {
      const theta = random(0, TAU);
      const phi = random(.22, Math.PI - .22);
      const radius = random(1.18, 1.48);
      const direction = Math.random() < .5 ? -1 : 1;
      const length = random(.045, .16);
      const bend = random(-.045, .045);
      const path = [];
      for (let j = 0; j < 4; j++) {
        const t = j / 3;
        const a = theta + direction * length * t;
        const p = phi + bend * Math.sin(t * Math.PI) + length * .22 * t;
        path.push(new THREE.Vector3(
          radius * Math.sin(p) * Math.cos(a),
          radius * Math.cos(p),
          radius * Math.sin(p) * Math.sin(a)
        ));
      }
      for (let j = 0; j < path.length - 1; j++) circuitPositions.push(...path[j].toArray(), ...path[j + 1].toArray());
      if (i % 2 === 0) nodePositions.push(...path[0].toArray(), ...path[3].toArray());
    }
    const circuitGeometry = new THREE.BufferGeometry();
    circuitGeometry.setAttribute('position', new THREE.Float32BufferAttribute(circuitPositions, 3));
    const circuitLines = new THREE.LineSegments(circuitGeometry, new THREE.LineBasicMaterial({ color: 0xffa33b, transparent: true, opacity: .62, blending: THREE.AdditiveBlending, depthWrite: false }));
    architectureGroup.add(circuitLines);

    const nodeGeometry = new THREE.BufferGeometry();
    nodeGeometry.setAttribute('position', new THREE.Float32BufferAttribute(nodePositions, 3));
    const nodePoints = new THREE.Points(nodeGeometry, new THREE.PointsMaterial({ color: 0xffe0a0, size: .026, transparent: true, opacity: .9, blending: THREE.AdditiveBlending, depthWrite: false }));
    architectureGroup.add(nodePoints);

    // ETAPA 5 — arquitetura mecânica assimétrica.
    // Trilhas angulares, placas, conectores e arcos incompletos substituem a leitura de "bola de arame".
    const surfaceMechanics = new THREE.Group();
    coreGroup.add(surfaceMechanics);
    const tracePositions = [];
    const traceNodes = [];
    const componentGroup = new THREE.Group();
    surfaceMechanics.add(componentGroup);
    const traceCount = Math.round(quality * 138);
    for (let i = 0; i < traceCount; i++) {
      const theta = random(0, TAU);
      const phi = random(.28, Math.PI - .28);
      const radius = random(1.28, 1.53);
      const direction = Math.random() < .5 ? -1 : 1;
      const step = random(.035, .105);
      const bendAt = random(.25, .72);
      const coords = [];
      // Caminho em pequenos trechos quase ortogonais, projetado na superfície esférica.
      const samples = [0, bendAt, bendAt + random(.08, .2), 1];
      let offsetPhi = 0;
      for (let j = 0; j < samples.length; j++) {
        if (j === 2) offsetPhi += (Math.random() < .5 ? -1 : 1) * step * .9;
        const t = samples[j];
        const a = theta + direction * step * 2.8 * t;
        const ph = clamp(phi + offsetPhi + step * .65 * t, .12, Math.PI - .12);
        coords.push(new THREE.Vector3(
          radius * Math.sin(ph) * Math.cos(a),
          radius * Math.cos(ph),
          radius * Math.sin(ph) * Math.sin(a)
        ));
      }
      for (let j = 0; j < coords.length - 1; j++) tracePositions.push(...coords[j].toArray(), ...coords[j + 1].toArray());
      if (i % 3 === 0) traceNodes.push(...coords[1].toArray(), ...coords[3].toArray());

      // Pequenos módulos retangulares nos terminais das trilhas.
      if (i % 2 === 0) {
        const point = coords[1];
        const module = new THREE.Mesh(
          new THREE.BoxGeometry(random(.018, .045), random(.035, .095), .014),
          i % 8 === 0 ? bright : gold
        );
        module.position.copy(point);
        module.lookAt(point.clone().multiplyScalar(2));
        module.rotateZ(random(-.8, .8));
        componentGroup.add(module);
      }
    }
    const traceGeometry = new THREE.BufferGeometry();
    traceGeometry.setAttribute('position', new THREE.Float32BufferAttribute(tracePositions, 3));
    const traceLines = new THREE.LineSegments(traceGeometry, new THREE.LineBasicMaterial({
      color: 0xffb34e, transparent: true, opacity: .64,
      blending: THREE.AdditiveBlending, depthWrite: false
    }));
    surfaceMechanics.add(traceLines);
    const traceNodeGeometry = new THREE.BufferGeometry();
    traceNodeGeometry.setAttribute('position', new THREE.Float32BufferAttribute(traceNodes, 3));
    const traceNodePoints = new THREE.Points(traceNodeGeometry, new THREE.PointsMaterial({
      color: 0xffedc5, size: .021, transparent: true, opacity: .9,
      blending: THREE.AdditiveBlending, depthWrite: false
    }));
    surfaceMechanics.add(traceNodePoints);

    // Arcos quebrados em planos oblíquos: não formam uma única grade regular.
    const brokenArcGroup = new THREE.Group();
    surfaceMechanics.add(brokenArcGroup);
    for (let i = 0; i < 40; i++) {
      const radius = random(1.38, 1.91);
      const start = random(0, TAU);
      const span = random(.16, 1.35);
      const points = [];
      const count = Math.max(5, Math.ceil(span * 22));
      for (let j = 0; j <= count; j++) {
        const a = start + span * j / count;
        const wobble = Math.sin(a * random(1.1, 2.2) + i) * random(.006, .025);
        points.push(new THREE.Vector3((radius + wobble) * Math.cos(a), (radius + wobble) * Math.sin(a), random(-.012, .012)));
      }
      const arc = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(points),
        new THREE.LineBasicMaterial({
          color: i % 7 === 0 ? 0xffedbd : 0xff9a2d,
          transparent: true, opacity: random(.22, .66),
          blending: THREE.AdditiveBlending, depthWrite: false
        })
      );
      arc.rotation.set(random(-1.4, 1.4), random(-1.4, 1.4), random(0, TAU));
      brokenArcGroup.add(arc);
    }

    // Placas e pequenas barras em setores selecionados, criando assimetria mecânica.
    for (let i = 0; i < 42; i++) {
      const theta = random(0, TAU), phi = random(.35, Math.PI - .35), radius = random(1.32, 1.55);
      const normal = new THREE.Vector3(Math.sin(phi) * Math.cos(theta), Math.cos(phi), Math.sin(phi) * Math.sin(theta)).normalize();
      const plate = new THREE.Mesh(
        new THREE.BoxGeometry(random(.035, .105), random(.018, .052), .012),
        i % 6 === 0 ? bright : gold
      );
      plate.position.copy(normal).multiplyScalar(radius);
      plate.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), normal);
      plate.rotateZ(random(0, TAU));
      componentGroup.add(plate);
    }

    // ETAPA 7 — fragmentos de energia e profundidade de projeção.
    // Distribuição em focos irregulares (não uma nuvem uniforme) para lembrar o holograma cinematográfico.
    const energyField = new THREE.Group();
    coreGroup.add(energyField);
    const energyLayers = [];
    const energyColors = [0xff7d1b, 0xffa638, 0xffd28a, 0xffefc4];
    const energyCenters = [
      { theta: .35, phi: .82 }, { theta: 2.05, phi: 1.42 },
      { theta: 3.62, phi: 1.05 }, { theta: 5.12, phi: 1.92 },
      { theta: 4.45, phi: .48 }, { theta: 1.25, phi: 2.48 }
    ];
    function wrappedAngleDelta(a, b) { return Math.atan2(Math.sin(a - b), Math.cos(a - b)); }
    function addEnergyLayer(count, radiusMin, radiusMax, size, opacity, zBias, spin) {
      const positions = new Float32Array(count * 3);
      for (let i = 0; i < count; i++) {
        const center = energyCenters[i % energyCenters.length];
        // Mistura de pontos agrupados e pontos soltos para quebrar a simetria.
        const clustered = Math.random() < .76;
        const theta = clustered ? center.theta + random(-.34, .34) : random(0, TAU);
        const phi = clamp((clustered ? center.phi + random(-.30, .30) : random(.12, Math.PI - .12)), .08, Math.PI - .08);
        const radius = random(radiusMin, radiusMax);
        const sinPhi = Math.sin(phi);
        positions[i * 3] = Math.cos(theta) * sinPhi * radius;
        positions[i * 3 + 1] = Math.cos(phi) * radius;
        positions[i * 3 + 2] = Math.sin(theta) * sinPhi * radius + zBias;
      }
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      const material = new THREE.PointsMaterial({
        color: energyColors[Math.floor(random(0, energyColors.length))], size,
        transparent: true, opacity, blending: THREE.AdditiveBlending,
        depthWrite: false, sizeAttenuation: true
      });
      const points = new THREE.Points(geometry, material);
      const group = new THREE.Group(); group.add(points);
      group.userData.spin = spin;
      energyField.add(group); energyLayers.push(group);
      return group;
    }
    addEnergyLayer(Math.round(quality * 620), 1.36, 1.88, .014, .68, -.10, .026);
    addEnergyLayer(Math.round(quality * 360), 1.48, 2.02, .022, .82, .13, -.041);
    addEnergyLayer(Math.round(quality * 190), .72, 1.34, .012, .62, .20, .058);

    // Rastros curtos e quebrados: brilham em setores específicos, como descargas de energia.
    const sparkPositions = [];
    const sparkHotspots = [
      { a: .55, p: .95 }, { a: 2.35, p: 1.72 },
      { a: 3.75, p: 1.18 }, { a: 5.55, p: 2.10 }
    ];
    for (let i = 0; i < Math.round(quality * 230); i++) {
      const hot = sparkHotspots[i % sparkHotspots.length];
      const a = hot.a + random(-.42, .42);
      const phi = clamp(hot.p + random(-.38, .38), .12, Math.PI - .12);
      const r = random(1.34, 1.94);
      const len = random(.018, .095);
      const x = Math.cos(a) * Math.sin(phi) * r;
      const y = Math.cos(phi) * r;
      const z = Math.sin(a) * Math.sin(phi) * r;
      const tangent = new THREE.Vector3(-Math.sin(a), random(-.22, .22), Math.cos(a)).normalize();
      const start = new THREE.Vector3(x, y, z);
      const end = start.clone().add(tangent.multiplyScalar(len));
      sparkPositions.push(...start.toArray(), ...end.toArray());
    }
    const sparkGeometry = new THREE.BufferGeometry();
    sparkGeometry.setAttribute('position', new THREE.Float32BufferAttribute(sparkPositions, 3));
    const sparkMaterial = new THREE.LineBasicMaterial({ color: 0xffc16b, transparent: true, opacity: .72, blending: THREE.AdditiveBlending, depthWrite: false });
    const sparks = new THREE.LineSegments(sparkGeometry, sparkMaterial);
    energyField.add(sparks);

    // Fragmentos planos em três planos de profundidade; alguns ficam à frente e outros atrás do núcleo.
    const shardGroup = new THREE.Group();
    energyField.add(shardGroup);
    for (let i = 0; i < Math.round(quality * 92); i++) {
      const a = random(0, TAU), phi = random(.18, Math.PI - .18), r = random(1.42, 1.92);
      const normal = new THREE.Vector3(Math.sin(phi) * Math.cos(a), Math.cos(phi), Math.sin(phi) * Math.sin(a)).normalize();
      const shard = new THREE.Mesh(
        new THREE.BoxGeometry(random(.009, .022), random(.025, .095), random(.004, .012)),
        new THREE.MeshBasicMaterial({ color: i % 9 === 0 ? 0xffedc4 : 0xff9a2d, transparent: true, opacity: random(.24, .72), blending: THREE.AdditiveBlending, depthWrite: false })
      );
      shard.position.copy(normal).multiplyScalar(r);
      shard.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), normal);
      shard.rotateZ(random(0, TAU));
      shardGroup.add(shard);
    }
    shardGroup.userData.spin = -.019;

    // Uma pequena coroa técnica no centro reforça a leitura de mecanismo, sem virar uma esfera sólida.
    const focalCrown = new THREE.Group();
    coreMechanism.add(focalCrown);
    for (let i = 0; i < 16; i++) {
      const a = i / 16 * TAU;
      const bar = new THREE.Mesh(
        new THREE.BoxGeometry(.018, i % 4 === 0 ? .16 : .09, .012),
        i % 4 === 0 ? bright : gold
      );
      bar.position.set(Math.cos(a) * .78, Math.sin(a) * .78, random(-.035, .035));
      bar.rotation.z = a + Math.PI / 2;
      focalCrown.add(bar);
    }

    // ETAPA 6 — íris mecânica e arquitetura radial legível.
    // As lâminas são peças independentes; o conjunto gira lentamente sem alterar o tamanho do núcleo.
    const shutterGroup = new THREE.Group();
    coreMechanism.add(shutterGroup);
    const shutterBlades = [];
    const bladeShape = new THREE.Shape();
    // Lâmina estreita e tangencial: evita o desenho de pétalas/estrela no centro.
    bladeShape.moveTo(.115, -.012);
    bladeShape.lineTo(.455, -.034);
    bladeShape.lineTo(.515, -.006);
    bladeShape.lineTo(.205, .022);
    bladeShape.lineTo(.125, .014);
    bladeShape.closePath();
    const bladeGeometry = new THREE.ShapeGeometry(bladeShape, 2);
    for (let i = 0; i < 12; i++) {
      const pivot = new THREE.Group();
      pivot.rotation.z = i / 12 * TAU;
      const bladeMaterial = new THREE.MeshBasicMaterial({
        color: i % 4 === 0 ? 0xffe6ae : 0xffa43b,
        transparent: true, opacity: i % 4 === 0 ? .24 : .13,
        side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false
      });
      const blade = new THREE.Mesh(bladeGeometry, bladeMaterial);
      blade.position.z = .018 + (i % 3) * .006;
      pivot.add(blade);
      const edge = new THREE.LineSegments(
        new THREE.EdgesGeometry(bladeGeometry),
        new THREE.LineBasicMaterial({ color: 0xffd18a, transparent: true, opacity: .72, blending: THREE.AdditiveBlending, depthWrite: false })
      );
      edge.position.copy(blade.position);
      pivot.add(edge);
      const hinge = new THREE.Mesh(
        new THREE.CircleGeometry(.026, 12),
        new THREE.MeshBasicMaterial({ color: 0xffffdc, transparent: true, opacity: .78, blending: THREE.AdditiveBlending, depthWrite: false })
      );
      hinge.position.set(.132, 0, .032);
      pivot.add(hinge);
      shutterGroup.add(pivot);
      shutterBlades.push(pivot);
    }

    // Coroas técnicas com setores bem definidos, dentes e intervalos escuros.
    const gearGroup = new THREE.Group();
    coreMechanism.add(gearGroup);
    const gearRings = [];
    const gearSpecs = [
      { radius: .86, count: 24, span: .16, color: 0xffd18a },
      { radius: 1.02, count: 32, span: .105, color: 0xff9b2e },
      { radius: 1.19, count: 28, span: .13, color: 0xffc36b }
    ];
    gearSpecs.forEach((spec, ringIndex) => {
      const group = new THREE.Group();
      for (let i = 0; i < spec.count; i++) {
        const start = i / spec.count * TAU + spec.span * .5;
        const end = (i + 1) / spec.count * TAU - spec.span * .5;
        const pts = [];
        const steps = 5;
        for (let j = 0; j <= steps; j++) {
          const a = start + (end - start) * j / steps;
          pts.push(new THREE.Vector3(Math.cos(a) * spec.radius, Math.sin(a) * spec.radius, .012 * (ringIndex - 1)));
        }
        const arc = new THREE.Line(
          new THREE.BufferGeometry().setFromPoints(pts),
          new THREE.LineBasicMaterial({ color: spec.color, transparent: true, opacity: .72, blending: THREE.AdditiveBlending, depthWrite: false })
        );
        group.add(arc);
        // Dentes curtos tangenciais em intervalos alternados.
        if (i % (ringIndex === 1 ? 2 : 1) === 0) {
          const tooth = new THREE.Mesh(
            new THREE.BoxGeometry(ringIndex === 1 ? .055 : .042, .012, .009),
            new THREE.MeshBasicMaterial({ color: spec.color, transparent: true, opacity: .68, blending: THREE.AdditiveBlending, depthWrite: false })
          );
          tooth.position.set(Math.cos((start + end) * .5) * spec.radius, Math.sin((start + end) * .5) * spec.radius, .02 * (ringIndex - 1));
          tooth.rotation.z = (start + end) * .5 + Math.PI / 2;
          group.add(tooth);
        }
      }
      group.rotation.z = ringIndex * .19;
      group.userData.spin = (ringIndex % 2 ? -1 : 1) * (.035 + ringIndex * .012);
      gearGroup.add(group);
      gearRings.push(group);
    });

    // Raios técnicos curtos ligam as coroas sem preencher o holograma com uma malha contínua.
    const radialPositions = [];
    for (let i = 0; i < 16; i++) {
      const a = i / 16 * TAU + .08;
      const r0 = .72, r1 = .82 + (i % 3) * .035;
      radialPositions.push(Math.cos(a) * r0, Math.sin(a) * r0, .025,
                            Math.cos(a) * r1, Math.sin(a) * r1, .025);
    }
    const radialGeometry = new THREE.BufferGeometry();
    radialGeometry.setAttribute('position', new THREE.Float32BufferAttribute(radialPositions, 3));
    const radialLinks = new THREE.LineSegments(radialGeometry, new THREE.LineBasicMaterial({
      color: 0xffffd0, transparent: true, opacity: .72,
      blending: THREE.AdditiveBlending, depthWrite: false
    }));
    gearGroup.add(radialLinks);

    // Faixa de varredura inclinada, com brilho discreto para reforçar a leitura 3D.
    const scanGroup = new THREE.Group();
    const scan = new THREE.Mesh(
      new THREE.TorusGeometry(1.58, .018, 5, 220, Math.PI * 1.28),
      new THREE.MeshBasicMaterial({ color: 0xffd28a, transparent: true, opacity: .42, blending: THREE.AdditiveBlending, depthWrite: false })
    );
    scanGroup.add(scan);
    scanGroup.rotation.set(.72, -.38, .4);
    scanGroup.userData.spin = -.16;
    architectureGroup.add(scanGroup);

    // ETAPA 8 — marcadores de varredura percorrem órbitas curvas; não são raios nem feixes.
    const scanPulseGroup = new THREE.Group();
    architectureGroup.add(scanPulseGroup);
    const scanPulses = [];
    for (let i = 0; i < 9; i++) {
      const radius = .88 + (i % 3) * .19;
      const pulse = new THREE.Mesh(
        new THREE.SphereGeometry(i % 3 === 0 ? .018 : .012, 8, 6),
        new THREE.MeshBasicMaterial({ color: i % 3 === 0 ? 0xffffd0 : 0xffa43b, transparent: true, opacity: .82, blending: THREE.AdditiveBlending, depthWrite: false })
      );
      pulse.userData = { radius, phase: i / 9 * TAU, speed: (i % 2 ? -1 : 1) * (.22 + (i % 4) * .035), tilt: (i % 3 - 1) * .22 };
      scanPulseGroup.add(pulse);
      scanPulses.push(pulse);
    }

    // ETAPA 3 — painéis holográficos flutuantes ao redor do núcleo.
    // Os cartões são texturas Canvas aplicadas em planos 3D: leves e sem dependências extras.
    const panelGroup = new THREE.Group();
    scene.add(panelGroup);
    const panelSpecs = [
      { x: -2.22, y: 1.18, z: .12, w: 1.18, h: .72, title: 'CORE ANALYSIS', code: 'NÚCLEO // 3D', value: 'ONLINE', bars: [.82, .56, .91] },
      { x:  2.18, y: 1.08, z: -.18, w: 1.16, h: .70, title: 'SENSOR ARRAY', code: 'SENSORES', value: 'ACTIVE', bars: [.68, .88, .48] },
      { x: -2.18, y:-1.18, z: -.12, w: 1.16, h: .70, title: 'DATA STREAM', code: 'FLUXO DE DADOS', value: 'LIVE', bars: [.92, .72, .62] },
      { x:  2.20, y:-1.16, z: .16, w: 1.20, h: .72, title: 'NEURAL LINK', code: 'INTERFACE', value: 'READY', bars: [.76, .94, .58] }
    ];
    const hologramPanels = [];
    function panelTexture(spec) {
      const canvas = document.createElement('canvas');
      canvas.width = 512; canvas.height = 300;
      const c = canvas.getContext('2d');
      c.clearRect(0, 0, 512, 300);
      c.fillStyle = 'rgba(8,13,18,.72)'; c.fillRect(5, 5, 502, 290);
      c.strokeStyle = 'rgba(255,166,66,.88)'; c.lineWidth = 3; c.strokeRect(6, 6, 500, 288);
      c.strokeStyle = 'rgba(255,194,112,.28)'; c.lineWidth = 1;
      c.beginPath(); c.moveTo(22, 66); c.lineTo(490, 66); c.stroke();
      c.fillStyle = '#ffd18a'; c.font = 'bold 25px Segoe UI, sans-serif'; c.fillText(spec.title, 24, 44);
      c.fillStyle = 'rgba(255,190,110,.72)'; c.font = '18px Segoe UI, sans-serif'; c.fillText(spec.code, 24, 102);
      c.fillStyle = '#fff0ce'; c.font = 'bold 31px Segoe UI, sans-serif'; c.fillText(spec.value, 24, 151);
      spec.bars.forEach((v, i) => {
        const y = 190 + i * 27;
        c.fillStyle = 'rgba(255,167,69,.18)'; c.fillRect(24, y, 360, 9);
        c.fillStyle = i === 1 ? 'rgba(255,218,153,.9)' : 'rgba(255,145,43,.86)'; c.fillRect(24, y, 360 * v, 9);
      });
      c.fillStyle = 'rgba(255,202,133,.65)'; c.font = '14px monospace'; c.fillText('J.A.R.V.I.S.  /  HOLOGRAPHIC UI', 24, 278);
      const texture = new THREE.CanvasTexture(canvas);
      texture.colorSpace = THREE.SRGBColorSpace;
      return texture;
    }
    panelSpecs.forEach((spec, index) => {
      const group = new THREE.Group();
      const material = new THREE.MeshBasicMaterial({ map: panelTexture(spec), transparent: true, opacity: .78, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending });
      const card = new THREE.Mesh(new THREE.PlaneGeometry(spec.w, spec.h), material);
      group.add(card);
      group.position.set(spec.x, spec.y, spec.z);
      group.userData.baseY = spec.y;
      group.userData.phase = index * 1.7;
      group.userData.side = spec.x < 0 ? -1 : 1;
      panelGroup.add(group);
      hologramPanels.push(group);

      // Linha fina de ligação entre o painel e o campo do núcleo.
      const anchor = new THREE.Vector3(spec.x * .72, spec.y * .72, spec.z * .55);
      const edge = new THREE.Vector3(spec.x + (spec.x < 0 ? spec.w * .48 : -spec.w * .48), spec.y, spec.z);
      const connectorGeometry = new THREE.BufferGeometry().setFromPoints([anchor, edge]);
      const connector = new THREE.Line(connectorGeometry, new THREE.LineBasicMaterial({ color: 0xffad50, transparent: true, opacity: .34, blending: THREE.AdditiveBlending, depthWrite: false }));
      panelGroup.add(connector);
      const node = new THREE.Mesh(new THREE.SphereGeometry(.025, 8, 8), new THREE.MeshBasicMaterial({ color: 0xffdfaa, transparent: true, opacity: .9, blending: THREE.AdditiveBlending }));
      node.position.copy(anchor); panelGroup.add(node);
    });

    // ═════ ETAPA 15 — evolução do holograma ═════
    // 1) Casca holográfica: Fresnel (borda luminosa), grade lat/long, faixa de varredura volumétrica.
    const holoUniforms = { uTime: { value: 0 }, uColor: { value: new THREE.Color(0xff8a1f) }, uScan: { value: 0 }, uPulse: { value: 0 }, uGlow: { value: 1 } };
    const holoShell = new THREE.Mesh(new THREE.SphereGeometry(1.62, 64, 48), new THREE.ShaderMaterial({
      uniforms: holoUniforms, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      vertexShader: `varying vec3 vP; varying vec3 vN; varying vec3 vV;
        void main(){ vP = normalize(position); vec4 mv = modelViewMatrix * vec4(position, 1.0); vN = normalize(normalMatrix * normal); vV = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }`,
      fragmentShader: `uniform float uTime; uniform float uScan; uniform float uPulse; uniform float uGlow; uniform vec3 uColor;
        varying vec3 vP; varying vec3 vN; varying vec3 vV;
        float ln(float v, float n, float w){ float f = abs(fract(v * n) - .5); return 1.0 - smoothstep(0.0, w, f); }
        void main(){
          float fres = pow(1.0 - max(dot(normalize(vN), normalize(vV)), 0.0), 2.6);
          float lat = asin(clamp(vP.y, -1.0, 1.0)) / 3.14159, lon = atan(vP.z, vP.x) / 6.28318;
          float grid = max(ln(lat, 12.0, .035), ln(lon + uTime * .012, 24.0, .02)) * .22;
          float d1 = (vP.y - uScan) / .07, d2 = (vP.y + uScan * .6 - .3) / .025;
          float band = exp(-d1 * d1), band2 = exp(-d2 * d2) * .4;
          float a = (fres * .75 + grid * (.35 + fres) + band * .55 + band2) * uGlow * (1.0 + uPulse);
          gl_FragColor = vec4(mix(uColor, vec3(1.0, .93, .72), band * .7 + fres * .25) * a, a);
        }`
    }));
    coreGroup.add(holoShell);

    // 2) Circuitos 3D: vias radiais ligam a camada interna (r≈1.3–1.5) a uma camada externa de trilhas ortogonais.
    const circuitLayer = new THREE.Group(); coreGroup.add(circuitLayer);
    const viaPos = [], trailPos = [], padPos = [];
    const sph = (a, p, r) => new THREE.Vector3(r * Math.sin(p) * Math.cos(a), r * Math.cos(p), r * Math.sin(p) * Math.sin(a));
    for (let i = 0; i < Math.round(quality * 96); i++) {
      const th = random(0, TAU), ph = random(.3, Math.PI - .3), rIn = random(1.30, 1.50), rOut = 1.66 + random(0, .12);
      const a0 = sph(th, ph, rIn), a1 = sph(th, ph, rOut);
      const d1 = random(.05, .16) * (Math.random() < .5 ? -1 : 1), d2 = random(.03, .09) * (Math.random() < .5 ? -1 : 1);
      const b1 = sph(th + d1, ph, rOut), b2 = sph(th + d1, ph + d2, rOut);
      viaPos.push(...a0.toArray(), ...a1.toArray());
      trailPos.push(...a1.toArray(), ...b1.toArray(), ...b1.toArray(), ...b2.toArray());
      padPos.push(...a1.toArray(), ...b2.toArray());
    }
    const mkSeg = (arr, color, op) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(arr, 3)); return new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color, transparent: true, opacity: op, blending: THREE.AdditiveBlending, depthWrite: false })); };
    const viaLines = mkSeg(viaPos, 0xff8b20, .34), trailLines = mkSeg(trailPos, 0xffc36b, .55);
    const padGeo = new THREE.BufferGeometry(); padGeo.setAttribute('position', new THREE.Float32BufferAttribute(padPos, 3));
    const padPoints = new THREE.Points(padGeo, new THREE.PointsMaterial({ color: 0xffedc1, size: .024, transparent: true, opacity: .9, blending: THREE.AdditiveBlending, depthWrite: false }));
    circuitLayer.add(viaLines, trailLines, padPoints);

    // 3) Anéis orbitais giroscópicos com graduação e satélites.
    const gyro = new THREE.Group(); coreGroup.add(gyro);
    const gyroRings = [], satellites = [];
    [[2.26, .9, .2, .11], [2.40, -.6, .9, -.08], [2.54, .25, -.7, .06]].forEach(([r, rx, rz, sp], i) => {
      const g = new THREE.Group();
      g.add(new THREE.Mesh(new THREE.TorusGeometry(r, .004, 4, 200), new THREE.MeshBasicMaterial({ color: i % 2 ? 0xffc36b : 0xff9b2e, transparent: true, opacity: .5, blending: THREE.AdditiveBlending, depthWrite: false })));
      const t = [];
      for (let k = 0; k < 72; k++) { const a = k / 72 * TAU, r1 = r - (k % 6 ? .03 : .07); t.push(Math.cos(a) * r1, Math.sin(a) * r1, 0, Math.cos(a) * (r + .02), Math.sin(a) * (r + .02), 0); }
      g.add(mkSeg(t, 0xffd18a, .42));
      for (let k = 0; k < 2; k++) {
        const sat = new THREE.Mesh(new THREE.OctahedronGeometry(.045, 0), bright);
        sat.userData = { r, ph: i * 2.1 + k * Math.PI, sp: (i % 2 ? -1 : 1) * (.35 + i * .12) };
        g.add(sat); satellites.push(sat);
      }
      g.rotation.set(rx, 0, rz); g.userData.spin = sp; gyro.add(g); gyroRings.push(g);
    });

    // 4) Camadas geométricas (poliedros em arestas) com vértices luminosos.
    const geoLayer = new THREE.Group(); coreGroup.add(geoLayer);
    // Poliedros angulares removidos: as pontas externas destoavam da referência orgânica.
    const frames = [].map(([geo, color, op, spin]) => {
      const f = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color, transparent: true, opacity: op, blending: THREE.AdditiveBlending, depthWrite: false }));
      f.userData.spin = spin; geoLayer.add(f);
      if (op > .25) { const v = new THREE.Points(geo, new THREE.PointsMaterial({ color: 0xffedc1, size: .03, transparent: true, opacity: .85, blending: THREE.AdditiveBlending, depthWrite: false })); f.add(v); }
      return f;
    });

    // 5) Correntes de partículas energéticas em órbitas inclinadas (velocidade segue o estado).
    const streams = [];
    [[1.98, .5, .1, .30], [2.12, -.8, .5, -.22], [1.84, 1.2, -.4, .18]].forEach(([r, rx, rz, sp]) => {
      const n = Math.round(quality * 240), pos = new Float32Array(n * 3);
      for (let i = 0; i < n; i++) { const a = random(0, TAU), rr = r + random(-.04, .04); pos[i * 3] = Math.cos(a) * rr; pos[i * 3 + 1] = Math.sin(a) * rr; pos[i * 3 + 2] = random(-.03, .03); }
      const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      const pts = new THREE.Points(g, new THREE.PointsMaterial({ color: 0xffd28a, size: .016, transparent: true, opacity: .75, blending: THREE.AdditiveBlending, depthWrite: false }));
      const grp = new THREE.Group(); grp.add(pts); grp.rotation.set(rx, 0, rz); grp.userData.spin = sp; coreGroup.add(grp); streams.push(grp);
    });

    // Materiais que acompanham o matiz do estado visual (cor base guardada para interpolar).
    const tintables = [];
    [gold, bright, arcMaterial, circuitLines.material, traceLines.material, traceNodePoints.material, nodePoints.material, scan.material, sparks.material,
     stars.material, innerPoints.material, shell.material, tickMarks.material, viaLines.material, trailLines.material, padPoints.material,
     ...rings.map(r => r.material), ...segmentedRings.map(g => g.children[0].material), ...energyLayers.map(g => g.children[0].material),
     ...gyroRings.map(g => g.children[0].material), ...frames.map(f => f.material), ...streams.map(g => g.children[0].material)
    ].forEach(m => tintables.push({ m, base: m.color.clone() }));

    // Sequência de boot: cada subsistema ganha escala em uma janela própria.
    const bootUI = {
      root: document.getElementById('bootSequence'),
      title: document.getElementById('bootTitle'),
      status: document.getElementById('bootStatus'),
      progress: document.getElementById('bootProgress')
    };
    const bootDuration = 7.6;
    let bootTime = 0;
    const easeBoot = (time, start, end) => {
      const x = clamp((time - start) / (end - start), 0, 1);
      return x * x * (3 - 2 * x);
    };
    const bootStages = [
      { at: 0, title: 'INICIALIZANDO NÚCLEO', status: 'AGUARDANDO ENERGIA PRIMÁRIA...' },
      { at: 1.0, title: 'REATIVANDO REATOR CENTRAL', status: 'EMISSOR CENTRAL // ENERGIA ESTÁVEL' },
      { at: 2.0, title: 'SINCRONIZANDO ARQUITETURA', status: 'ANÉIS E MATRIZES MECÂNICAS ONLINE' },
      { at: 3.1, title: 'MAPEANDO CAMPO HOLOGRÁFICO', status: 'CIRCUITOS // SENSORES // PARTÍCULAS' },
      { at: 4.5, title: 'CARREGANDO CAMADAS DE ENERGIA', status: 'FLUXO DE DADOS E NÓS DE ENERGIA ATIVOS' },
      { at: 5.8, title: 'ESTABELECENDO INTERFACES', status: 'PAINÉIS E CONEXÕES SINCRONIZADOS' },
      { at: 7.0, title: 'J.A.R.V.I.S. ONLINE', status: 'TODOS OS SISTEMAS OPERACIONAIS' }
    ];
    // Começa realmente apagado; os grupos são revelados no cronograma do boot.
    coreGroup.scale.setScalar(.001);
    coreMechanism.scale.setScalar(.001);
    architectureGroup.scale.setScalar(.001);
    surfaceMechanics.scale.setScalar(.001);
    energyField.scale.setScalar(.001);
    panelGroup.scale.setScalar(.001);

    let state = 'standby', target = STATES.standby, level = 0, targetLevel = 0, speedScale = 1;
    const cur = { speed: .22, glow: .72, pulse: .10, scan: .35, flow: .6, mix: 0 };
    const tintColor = new THREE.Color(STATES.standby.tint), tintTarget = new THREE.Color();
    let yaw = 0, pitch = 0, dragging = false, lastX = 0, lastY = 0;
    let frameId = 0, running = true, lastTime = 0, elapsed = 0;
    const pointerDown = e => { dragging = true; lastX = e.clientX; lastY = e.clientY; container.setPointerCapture?.(e.pointerId); };
    const pointerMove = e => {
      if (!dragging) return;
      yaw += (e.clientX - lastX) * .006;
      pitch = clamp(pitch + (e.clientY - lastY) * .005, -.85, .85);
      lastX = e.clientX; lastY = e.clientY;
    };
    const pointerUp = () => { dragging = false; };
    container.addEventListener('pointerdown', pointerDown);
    container.addEventListener('pointermove', pointerMove);
    container.addEventListener('pointerup', pointerUp);
    container.addEventListener('pointercancel', pointerUp);

    const resizeObserver = new ResizeObserver(() => {
      const w = Math.max(1, container.clientWidth), h = Math.max(1, container.clientHeight);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.position.z = w < 560 ? 8.5 : 7.4;
      camera.updateProjectionMatrix();
    });
    resizeObserver.observe(container);

    function animate(now) {
      if (!running) return;
      frameId = requestAnimationFrame(animate);
      const dt = lastTime ? Math.min(.05, (now - lastTime) / 1000) : .016;
      lastTime = now; elapsed += dt;
      bootTime = Math.min(bootDuration, bootTime + dt);
      const bootProgress = bootTime / bootDuration;
      coreGroup.scale.setScalar(1.035 * Math.max(.001, easeBoot(bootTime, 0, 1.35)));
      coreMechanism.scale.setScalar(Math.max(.001, easeBoot(bootTime, 1.0, 2.65)));
      architectureGroup.scale.setScalar(Math.max(.001, easeBoot(bootTime, 1.85, 3.45)));
      surfaceMechanics.scale.setScalar(Math.max(.001, easeBoot(bootTime, 2.7, 4.45)));
      energyField.scale.setScalar(Math.max(.001, easeBoot(bootTime, 3.8, 5.55)));
      panelGroup.scale.setScalar(Math.max(.001, easeBoot(bootTime, 5.25, 7.15)));
      if (bootUI.root) {
        bootUI.progress.style.width = `${Math.round(bootProgress * 100)}%`;
        let active = bootStages[0];
        for (const stage of bootStages) if (bootTime >= stage.at) active = stage;
        bootUI.title.textContent = active.title;
        bootUI.status.textContent = active.status;
        if (bootTime >= bootDuration) bootUI.root.classList.add('done');
      }
      const blend = 1 - Math.exp(-dt * 3.2);
      level += (targetLevel - level) * Math.min(1, dt * 10);
      const kS = 1 - Math.exp(-dt * 2.4);
      for (const key of ['speed', 'glow', 'pulse', 'scan', 'flow', 'mix']) cur[key] += (target[key] - cur[key]) * kS;
      tintColor.lerp(tintTarget.set(target.tint), kS);
      const speed = cur.speed * speedScale;
      if (!dragging) { yaw += dt * .045 * speed; pitch *= Math.pow(.45, dt); }
      coreGroup.rotation.set(pitch, yaw, Math.sin(elapsed * .13) * .035);
      // A escala do grupo é controlada pela sequência de inicialização.
      hologramPanels.forEach(panel => {
        panel.position.y = panel.userData.baseY + Math.sin(elapsed * .65 + panel.userData.phase) * .045;
        panel.rotation.y = Math.sin(elapsed * .32 + panel.userData.phase) * .035;
        panel.rotation.x = Math.cos(elapsed * .27 + panel.userData.phase) * .018;
        panel.children[0].material.opacity = .68 + .10 * (0.5 + 0.5 * Math.sin(elapsed * 1.6 + panel.userData.phase));
      });
      shell.rotation.y += dt * .10 * speed;
      shell.rotation.x = Math.sin(elapsed * .19) * .10;
      innerShell.rotation.y -= dt * .16 * speed;
      innerShell.rotation.z += dt * .08 * speed;
      stars.rotation.y += dt * .035 * speed;
      innerPoints.rotation.x -= dt * .05 * speed;
      arcGroup.rotation.y -= dt * .025 * speed;
      surfaceMechanics.rotation.y += dt * .032 * speed;
      surfaceMechanics.rotation.x = Math.sin(elapsed * .16) * .045;
      brokenArcGroup.rotation.z -= dt * .065 * speed;
      componentGroup.rotation.y += dt * .018 * speed;
      energyLayers.forEach(layer => { layer.rotation.y += dt * layer.userData.spin * speed; layer.rotation.x = Math.sin(elapsed * .22 + layer.userData.spin * 30) * .035; });
      shardGroup.rotation.z += dt * shardGroup.userData.spin * speed;
      sparks.rotation.y -= dt * .012 * speed;
      rings.forEach(r => { r.rotation.z += dt * r.userData.spin * speed; });
      segmentedRings.forEach(r => { r.rotation.z += dt * r.userData.spin * speed; });
      scanGroup.rotation.y += dt * scanGroup.userData.spin * speed;
      tickMarks.rotation.z += dt * .018 * speed;
      coreRings.forEach(r => { r.rotation.x += dt * r.userData.spinX * speed; r.rotation.y += dt * r.userData.spinY * speed; });
      irisGroup.rotation.z += dt * (target.fast ? .34 : .12) * speed;
      scanPulses.forEach(pulse => {
        const a = elapsed * pulse.userData.speed + pulse.userData.phase;
        const r = pulse.userData.radius;
        pulse.position.set(Math.cos(a) * r, Math.sin(a) * r * Math.cos(pulse.userData.tilt), Math.sin(a) * r * Math.sin(pulse.userData.tilt));
      });
      innerArcGroup.rotation.z -= dt * .11 * speed;
      coreBlockGroup.rotation.z += dt * .07 * speed;
      shutterGroup.rotation.z -= dt * (target.fast ? .19 : .065) * speed;
      gearRings.forEach(r => { r.rotation.z += dt * r.userData.spin * speed; });
      // A energia altera a intensidade luminosa, nunca o tamanho do núcleo.
      const energyFlicker = .88 + .12 * Math.sin(elapsed * (target.fast ? 8.5 : 3.2));
      core.material.opacity = clamp(.72 + level * .24 + energyFlicker * .08, .68, 1);
      halo.material.opacity = clamp(.045 + level * .045 + energyFlicker * .012, .035, .11);
      const glow = cur.glow + level * .22;
      bright.opacity = clamp(.72 * glow, .2, 1);
      gold.opacity = clamp(.48 * glow, .15, .8);
      arcMaterial.opacity = clamp(.36 * glow, .12, .72);
      circuitLines.material.opacity = clamp(.40 * glow, .14, .66);
      traceLines.material.opacity = clamp(.48 * glow, .18, .72);
      traceNodePoints.material.opacity = clamp(.70 * glow, .3, 1);
      nodePoints.material.opacity = clamp(.72 * glow, .25, 1);
      scan.material.opacity = clamp(.30 * glow + level * .16, .12, .58);
      scanPulses.forEach((pulse, i) => { pulse.material.opacity = clamp((.54 + .24 * Math.sin(elapsed * 2.4 + i)) * glow, .24, .95); });
      sparks.material.opacity = clamp(.46 * glow + .12 * Math.sin(elapsed * 4.7), .18, .78);
      energyLayers.forEach((layer, i) => { const pts = layer.children[0]; pts.material.opacity = clamp((.46 + .12 * Math.sin(elapsed * (2.1 + i * .8) + i)) * glow, .16, .88); });
      // ETAPA 15 — animação das novas camadas e aplicação do matiz do estado.
      const pulseWave = Math.sin(elapsed * (2.2 + cur.pulse * 5));
      holoShell.scale.setScalar(1 + cur.pulse * .018 * pulseWave);
      holoUniforms.uTime.value = elapsed;
      holoUniforms.uScan.value = Math.sin(elapsed * cur.scan * .9) * .95;
      holoUniforms.uPulse.value = cur.pulse * (.5 + .5 * pulseWave) * .5;
      holoUniforms.uGlow.value = cur.glow * (.85 + level * .4) * (state === 'error' ? (.7 + .3 * (Math.sin(elapsed * 14) > 0 ? 1 : 0)) : 1);
      holoUniforms.uColor.value.set(0xff8a1f).lerp(tintColor, Math.max(.2, cur.mix));
      gyroRings.forEach(g => { g.rotation.z += dt * g.userData.spin * speed; });
      satellites.forEach(sat => { const a = elapsed * sat.userData.sp * cur.flow + sat.userData.ph; sat.position.set(Math.cos(a) * sat.userData.r, Math.sin(a) * sat.userData.r, 0); sat.rotation.y += dt * 2; });
      frames.forEach(f => { f.rotation.y += dt * f.userData.spin * speed * 4; f.rotation.x += dt * f.userData.spin * speed * 2; });
      streams.forEach(g => { g.rotation.z += dt * g.userData.spin * cur.flow; });
      circuitLayer.rotation.y += dt * .02 * speed;
      viaLines.material.opacity = clamp(.26 * glow + .08 * Math.sin(elapsed * 3 * cur.flow), .1, .6);
      trailLines.material.opacity = clamp(.42 * glow, .15, .8);
      padPoints.material.opacity = clamp(.7 * glow, .3, 1);
      for (const t of tintables) t.m.color.copy(t.base).lerp(tintColor, cur.mix);
      renderer.render(scene, camera);
    }
    frameId = requestAnimationFrame(animate);

    const api = {
      setState(next) { const k = ALIAS[next] || next; if (STATES[k]) { state = k; target = STATES[k]; } return api; },
      setSpeedScale(v) { speedScale = clamp(Number(v) || 1, .1, 3); return api; },
      replayStartup() {
        bootTime = 0;
        bootUI.root?.classList.remove('done');
        if (bootUI.root) bootUI.root.style.opacity = '1';
        coreGroup.scale.setScalar(.001);
        coreMechanism.scale.setScalar(.001);
        architectureGroup.scale.setScalar(.001);
        surfaceMechanics.scale.setScalar(.001);
        energyField.scale.setScalar(.001);
        panelGroup.scale.setScalar(.001);
        return api;
      },
      getState() { return state; },
      setLevel(value) { targetLevel = clamp(Number(value) || 0, 0, 1); return api; },
      setQuality(value) { renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, maxDpr) * clamp(value, .25, 1)); return api; },
      start() { if (!running) { running = true; lastTime = 0; frameId = requestAnimationFrame(animate); } return api; },
      stop() { running = false; cancelAnimationFrame(frameId); return api; },
      destroy() {
        api.stop(); resizeObserver.disconnect();
        container.removeEventListener('pointerdown', pointerDown);
        container.removeEventListener('pointermove', pointerMove);
        container.removeEventListener('pointerup', pointerUp);
        container.removeEventListener('pointercancel', pointerUp);
        renderer.dispose(); container.replaceChildren();
      }
    };
    return api;
  }


const globalObj = typeof window !== "undefined" ? window : globalThis;
globalObj.JarvisOrb = {
  STATES,
  ALIAS,
  mount(target, options) {
    const container = typeof target === "string" ? document.querySelector(target) : target;
    if (!container) throw new Error("JarvisOrb: elemento do holograma não encontrado");
    return createOrb(container, options);
  }
};
export { createOrb, STATES, ALIAS };
