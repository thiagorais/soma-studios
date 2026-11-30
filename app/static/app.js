import { SoundTouchNode } from './soundtouch.js';
import { svgViolao, svgPiano } from './acordes.js';

const TODAS = {
  vocals: { nome: 'Voz', cor: 'voz' },
  drums: { nome: 'Bateria', cor: 'bateria' },
  bass: { nome: 'Baixo', cor: 'baixo' },
  guitar: { nome: 'Guitarra', cor: 'guitarra' },
  piano: { nome: 'Piano', cor: 'piano' },
  other: { nome: 'Outros', cor: 'outros' },
  instrumental: { nome: 'Instrumental', cor: 'instrumental' },
  instrumentos: { nome: 'Instrumentos', cor: 'guitarra' },
  restante: { nome: 'Resto da música', cor: 'outros' },
  original: { nome: 'Música completa', cor: 'instrumental' },
};
const nomeStem = (id) => atual?.nomes?.[id] || TODAS[id]?.nome || id;
const NOMES_ESCOLHA = { vocals: 'Voz', instrumental: 'Instrumental', drums: 'Bateria', bass: 'Baixo', instrumentos: 'Instrumentos' };
const SEIS = ['vocals', 'drums', 'bass', 'guitar', 'piano', 'other'];
const SUS = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const BEM = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B'];
const BEMOL_MAIOR = new Set([5, 10, 3, 8, 1]);
const BEMOL_MENOR = new Set([2, 7, 0, 5, 10, 3]);
let PPS = 70; // pixels por segundo na trilha de acordes (ajustado à música e ao modo palco)

const $ = (s) => document.querySelector(s);
const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue('--' + n).trim();
const el = {
  lista: $('#lista'), vazio: $('#vazio'), proc: $('#processando'), musica: $('#musica'),
  canais: $('#canais'), cursor: $('#cursor'), regua: $('#regua'), naoTocado: $('#nao-tocado'),
  faixaAc: $('#faixa-acordes'), trilhoAc: document.querySelector('.trilho-acordes'), diagrama: $('#diagrama'),
};

let qualidade = 'maxima';
let musicas = [];
let atualId = null;
let atual = null;
let stems = [];
let instrumento = localStorage.getItem('instrumento') || 'violao';

// ---------------- áudio ----------------
let ctx = null, st = null, bus = null, master = null, temST = true;
let buffers = {}, ganhos = {}, fontes = [], picos = {};
let tocando = false, inicioCtx = 0, inicioPos = 0, duracao = 0;
let tempo = 1, semis = 0;
let canal = {};
const loop = { a: null, b: null, on: false };
let blocos = [], acordeIdx = -1;
let metro = false, proxBatida = 0;

async function garantirCtx() {
  if (ctx) return;
  ctx = new AudioContext({ latencyHint: 'interactive' });
  bus = ctx.createGain();
  master = ctx.createGain();
  master.gain.value = +$('#master').value;
  master.connect(ctx.destination);
  try {
    await SoundTouchNode.register(ctx, '/static/soundtouch-processor.js');
    st = new SoundTouchNode({ context: ctx });
    st.connect(master);
  } catch (e) {
    temST = false;
    console.warn('Sem AudioWorklet', e);
    ['#tom-menos', '#tom-mais', '#vel'].forEach((s) => ($(s).disabled = true));
    avisar('Este sistema não permite mudar tom e velocidade em tempo real', 4000);
  }
  rotear();
}

let viaST = null;
function rotear() {
  const precisa = temST && !(tempo === 1 && semis === 0);
  if (precisa === viaST) return;
  viaST = precisa;
  bus.disconnect();
  bus.connect(precisa ? st : master);
}

const posicao = () => (!tocando ? inicioPos : Math.min(duracao, inicioPos + Math.max(0, ctx.currentTime - inicioCtx) * tempo));

function pararFontes() {
  fontes.forEach((f) => { try { f.stop(); } catch {} f.disconnect(); });
  fontes = [];
}

let contagem = localStorage.getItem('contagem') === '1';
function clique(quando, forte, vol = 1) {
  const o = ctx.createOscillator(), g = ctx.createGain();
  o.frequency.value = forte ? 1760 : 1320;
  g.gain.setValueAtTime((forte ? 0.5 : 0.3) * vol, quando);
  g.gain.exponentialRampToValueAtTime(0.001, quando + 0.05);
  o.connect(g).connect(ctx.destination);
  o.start(quando); o.stop(quando + 0.06);
}
function tocar(contar = false) {
  if (!duracao || !Object.keys(buffers).length) return;
  if (inicioPos >= duracao - 0.05) inicioPos = 0;
  pararFontes();
  let quando = ctx.currentTime + 0.03;
  if (contar && atual?.analise?.bpm) {
    // contagem de 1 compasso (4 tempos) no andamento atual antes de entrar a música
    const batida = 60 / (atual.analise.bpm * tempo);
    for (let i = 0; i < 4; i++) clique(quando + i * batida, i === 0, 1.2);
    quando += 4 * batida;
  }
  for (const id of stems) {
    const b = buffers[id];
    if (!b) continue;
    const f = ctx.createBufferSource();
    f.buffer = b;
    f.playbackRate.value = tempo;
    f.connect(ganhos[id]);
    f.start(quando, inicioPos);
    fontes.push(f);
  }
  if (st) st.playbackRate.value = tempo;
  inicioCtx = quando;
  tocando = true;
  reiniciarMetro();
  iconePlay();
}

function pausar() {
  inicioPos = posicao();
  tocando = false;
  pararFontes();
  iconePlay();
}

function irPara(t) {
  t = Math.max(0, Math.min(duracao, t));
  inicioPos = t;
  if (tocando) tocar();
  desenharPosicao(true);
}

function setTempo(v, salvar = true) {
  if (tocando) { inicioPos = posicao(); inicioCtx = ctx.currentTime; }
  tempo = Math.round(v * 100) / 100;
  fontes.forEach((f) => (f.playbackRate.value = tempo));
  if (st) st.playbackRate.value = tempo;
  if (bus) rotear();
  reiniciarMetro();
  $('#vel').value = Math.round(tempo * 100);
  $('#vel-val').textContent = Math.round(tempo * 100) + '%';
  atualizarLeituras();
  if (salvar) salvarMix();
}

function setSemis(v, salvar = true) {
  semis = Math.max(-12, Math.min(12, v));
  if (st) st.pitchSemitones.value = semis;
  if (bus) rotear();
  $('#tom-val').textContent = semis > 0 ? '+' + semis : String(semis);
  atualizarLeituras();
  renderizarTextosAcordes();
  if (salvar) salvarMix();
}

function aplicarGanhos() {
  const algumSolo = stems.some((id) => canal[id]?.solo);
  for (const id of stems) {
    const c = canal[id], g = ganhos[id];
    if (!c || !g) continue;
    const ativo = !c.mudo && (!algumSolo || c.solo);
    g.gain.setTargetAtTime(ativo ? c.vol : 0, ctx.currentTime, 0.015);
    c.linha?.classList.toggle('calado', !ativo);
  }
}

function iconePlay() {
  $('#ico-play').toggleAttribute('hidden', tocando);
  $('#ico-pause').toggleAttribute('hidden', !tocando);
  $('#btn-play').setAttribute('aria-label', tocando ? 'Pausar' : 'Tocar');
}

// ---------------- metrônomo ----------------
function reiniciarMetro() {
  const b = atual?.analise?.batidas || [];
  const t = posicao();
  proxBatida = b.findIndex((x) => x >= t - 0.01);
  if (proxBatida < 0) proxBatida = b.length;
}
function agendarMetro() {
  if (!metro || !tocando) return;
  const b = atual?.analise?.batidas || [];
  const limite = posicao() + 0.2 * tempo;
  while (proxBatida < b.length && b[proxBatida] < limite) {
    const quando = inicioCtx + (b[proxBatida] - inicioPos) / tempo;
    if (quando >= ctx.currentTime) {
      const o = ctx.createOscillator(), g = ctx.createGain();
      const forte = proxBatida % 4 === 0;
      o.frequency.value = forte ? 1760 : 1320;
      g.gain.setValueAtTime(forte ? 0.5 : 0.3, quando);
      g.gain.exponentialRampToValueAtTime(0.001, quando + 0.05);
      o.connect(g).connect(ctx.destination);
      o.start(quando); o.stop(quando + 0.06);
    }
    proxBatida++;
  }
}

// ---------------- teoria ----------------
function bemolPara(raiz, modo) { return modo === 'maior' ? BEMOL_MAIOR.has(raiz) : BEMOL_MENOR.has(raiz); }
function usaBemol() {
  const tom = atual?.analise?.tom;
  return tom ? bemolPara((((tom.raiz + semis) % 12) + 12) % 12, tom.modo) : false;
}
const nota = (i, bemol) => (bemol ? BEM : SUS)[((i % 12) + 12) % 12];
function transpor(acorde, bemol = usaBemol()) {
  if (!acorde || acorde === 'N') return '—';
  const m = acorde.match(/^([A-G]#?)(.*)$/);
  return m ? nota(SUS.indexOf(m[1]) + semis, bemol) + m[2] : acorde;
}
function nomeTom(desloc = semis) {
  const tom = atual?.analise?.tom;
  if (!tom) return '—';
  const r = tom.raiz + desloc;
  return nota(r, bemolPara(((r % 12) + 12) % 12, tom.modo)) + (tom.modo === 'menor' ? 'm' : '');
}
const fmtBpm = (b) => (Math.abs(b - Math.round(b)) < 0.05 ? String(Math.round(b)) : b.toFixed(1).replace('.', ','));
const camelot = (raiz, modo) => {
  const rel = modo === 'maior' ? ((raiz % 12) + 12) % 12 : (((raiz + 3) % 12) + 12) % 12;
  return `${(((rel * 7) % 12) + 7) % 12 + 1}${modo === 'maior' ? 'B' : 'A'}`;
};
const nomeDe = (raiz, modo) => nota(raiz, bemolPara(raiz, modo)) + (modo === 'menor' ? 'm' : '');
const fmt = (t) => { t = Math.max(0, t); return `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`; };

function atualizarLeituras() {
  const a = atual?.analise;
  if (!a) return;
  const corr = atual.correcao || {};
  $('#info-tom').textContent = nomeTom(0);
  $('#info-cam').textContent = camelot(a.tom.raiz, a.tom.modo);
  $('#tom-cam').textContent = camelot(a.tom.raiz + semis, a.tom.modo);
  $('#btn-tom').title = atual.reanalisando ? 'Analisando de novo…' : 'Clique para conferir ou corrigir o tom';
  $('#info-bpm').textContent = fmtBpm(a.bpm);
  $('#btn-tom').classList.toggle('editado', !!corr.tom);
  $('#btn-bpm').classList.toggle('editado', !!corr.bpm);
  const altTom = !corr.tom && atual.det?.tom?.alternativa;
  $('#alt-tom').hidden = !altTom;
  if (altTom) $('#alt-tom').textContent = 'ou ' + nomeDe(altTom.raiz, altTom.modo);
  const altBpm = !corr.bpm && atual.det?.candidatos?.[0];
  $('#alt-bpm').hidden = !altBpm;
  if (altBpm) $('#alt-bpm').textContent = 'ou ' + fmtBpm(altBpm);
  $('#tom-ler').textContent = nomeTom();
  $('#vel-ler').textContent = `${fmtBpm(a.bpm * tempo)} BPM`;
}

// ---------------- acordes ----------------
function montarAcordes() {
  el.faixaAc.innerHTML = '';
  blocos = [];
  acordeIdx = -1;
  // escala da trilha: acordes curtos ganham espaço para o nome caber inteiro
  const durs = (atual?.analise?.acordes || []).filter((x) => x.acorde !== 'N').map((x) => x.fim - x.inicio).sort((p, q) => p - q);
  const curto = durs.length ? durs[Math.floor(durs.length * 0.2)] : 2;
  const largura = document.body.classList.contains('palco-on') ? 120 : 64;
  PPS = Math.min(260, Math.max(70, largura / Math.max(curto, 0.2)));
  for (const a of atual?.analise?.acordes || []) {
    const d = document.createElement('div');
    d.className = 'bloco' + (a.acorde === 'N' ? ' N' : '');
    d.style.left = a.inicio * PPS + 'px';
    d.style.width = Math.max(2, (a.fim - a.inicio) * PPS) + 'px';
    d.onclick = () => irPara(a.inicio);
    el.faixaAc.appendChild(d);
    blocos.push({ ...a, d });
  }
  renderizarTextosAcordes();
}
function renderizarTextosAcordes() {
  const bemol = usaBemol();
  for (const b of blocos) b.d.textContent = b.acorde === 'N' ? '·' : transpor(b.acorde, bemol);
  acordeIdx = -2;
  atualizarAcordeAtual(posicao());
}
function atualizarAcordeAtual(t) {
  const i = blocos.findIndex((b) => t >= b.inicio && t < b.fim);
  if (i === acordeIdx) return;
  blocos.forEach((b, k) => { b.d.classList.toggle('atual', k === i); b.d.classList.toggle('passou', k < i); });
  acordeIdx = i;
  const agora = blocos[i];
  const nome = agora ? transpor(agora.acorde) : '—';
  $('#acorde-atual').textContent = nome;
  $('#acorde-atual').classList.toggle('sem', nome === '—');
  const prox = blocos.slice(i + 1).find((b) => b.acorde !== 'N');
  $('#acorde-prox').textContent = prox ? transpor(prox.acorde) : '—';
  desenharDiagrama(nome === '—' ? (prox ? transpor(prox.acorde) : '') : nome);
}
let ultimoDiagrama = null;
function desenharDiagrama(nome) {
  const chave = instrumento + nome;
  if (chave === ultimoDiagrama) return;
  ultimoDiagrama = chave;
  const cor = '#6c66ff';
  el.diagrama.innerHTML = !nome ? '' : instrumento === 'piano' ? svgPiano(nome, cor) : svgViolao(nome, cor);
}

// ---------------- ondas ----------------
function calcularPicos(buf, n = 2400) {
  const ch = [buf.getChannelData(0), buf.numberOfChannels > 1 ? buf.getChannelData(1) : buf.getChannelData(0)];
  const passo = Math.floor(buf.length / n) || 1;
  const out = new Float32Array(n);
  let maior = 0;
  for (let i = 0; i < n; i++) {
    let m = 0;
    const fim = Math.min(buf.length, (i + 1) * passo);
    for (let j = i * passo; j < fim; j += 4) {
      const v = Math.abs(ch[0][j]) + Math.abs(ch[1][j]);
      if (v > m) m = v;
    }
    out[i] = m / 2;
    if (out[i] > maior) maior = out[i];
  }
  out.maior = maior;
  return out;
}

function desenharOnda(id) {
  const c = canal[id];
  if (!c) return;
  const cv = c.canvas, dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w * dpr; cv.height = h * dpr;
  const g = cv.getContext('2d');
  g.scale(dpr, dpr);
  const p = picos[id];
  if (!p) { g.fillStyle = cssVar('linha'); g.fillRect(0, h / 2, w, 1); return; }
  g.fillStyle = cssVar(TODAS[id].cor);
  const norm = Math.max(0.05, ...stems.map((x) => picos[x]?.maior || 0));
  const meio = h / 2;
  for (let x = 0; x < w; x++) {
    const a = Math.max(0.5, (p[Math.floor((x / w) * p.length)] / norm) * (meio - 4));
    g.fillRect(x, meio - a, 1, a * 2);
  }
}

function desenharTudo() {
  stems.forEach(desenharOnda);
  desenharRegua();
  desenharLoop();
  desenharPosicao(true);
}

function desenharRegua() {
  el.regua.innerHTML = '';
  const w = el.regua.clientWidth;
  if (!duracao || !w) return;
  const passo = [5, 10, 15, 30, 60].find((p) => (w / duracao) * p > 70) || 60;
  for (let t = 0; t < duracao; t += passo) {
    const sp = document.createElement('span');
    sp.style.left = (t / duracao) * 100 + '%';
    sp.textContent = fmt(t);
    el.regua.appendChild(sp);
  }
}

function xDeTempo(t) {
  const o = el.canais.querySelector('.onda');
  return o ? o.offsetLeft + (t / duracao) * o.clientWidth : 0;
}

function desenharLoop() {
  const area = $('#loop-area');
  if (loop.a == null || loop.b == null || !duracao) { area.hidden = true; return; }
  area.hidden = false;
  area.style.left = xDeTempo(loop.a) + 'px';
  area.style.width = xDeTempo(loop.b) - xDeTempo(loop.a) + 'px';
  area.style.opacity = loop.on ? 1 : 0.45;
}

let ultimoTexto = '';
function desenharPosicao(forcar) {
  if (!duracao) return;
  const t = posicao();
  const x = xDeTempo(t);
  el.cursor.style.left = x + 'px';
  el.naoTocado.style.left = x + 'px';
  const txt = fmt(t);
  if (txt !== ultimoTexto || forcar) { $('#pos').textContent = txt; ultimoTexto = txt; }
  el.faixaAc.style.transform = `translateX(${el.trilhoAc.clientWidth * 0.28 - t * PPS}px)`;
  atualizarAcordeAtual(t);
}

function quadro() {
  if (tocando) {
    const t = posicao();
    if (loop.on && loop.a != null && loop.b != null && t >= loop.b) irPara(loop.a);
    else if (t >= duracao - 0.01) { pausar(); inicioPos = duracao; }
    agendarMetro();
    desenharPosicao();
  }
  requestAnimationFrame(quadro);
}
requestAnimationFrame(quadro);

// ---------------- mix salvo por música ----------------
let timerMix;
function salvarMix() {
  if (!atual) return;
  clearTimeout(timerMix);
  const id = atual.id;
  timerMix = setTimeout(() => {
    const mix = { semis, tempo, metro, canais: {} };
    for (const s of stems) mix.canais[s] = { vol: canal[s].vol, mudo: canal[s].mudo, solo: canal[s].solo };
    if (atual) atual.mix = mix;
    fetch('/api/musicas/' + id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mix }) });
  }, 500);
}

// ---------------- correção de tom e BPM ----------------
function guardarDetectado(m) {
  const an = m.analise;
  m.det = { tom: { ...an.tom }, bpm: an.bpm, batidas: an.batidas || [], candidatos: an.bpm_candidatos || [] };
}
function gradeBatidas(det, novo) {
  const r = novo / det.bpm, b = det.batidas;
  if (Math.abs(r - 1) < 0.004) return b;
  if (Math.abs(r - 2) < 0.02) { const o = []; b.forEach((x, i) => { o.push(x); if (i + 1 < b.length) o.push((x + b[i + 1]) / 2); }); return o; }
  if (Math.abs(r - 0.5) < 0.01) return b.filter((_, i) => i % 2 === 0);
  const passo = 60 / novo, ini = b[0] ?? 0, o = [];
  for (let t = ini % passo; t < duracao; t += passo) o.push(t);
  return o;
}
function aplicarCorrecao(m) {
  if (!m?.analise) return;
  if (!m.det) guardarDetectado(m);
  const c = m.correcao || {};
  const tom = c.tom || m.det.tom;
  m.analise.tom = { ...m.det.tom, raiz: tom.raiz, modo: tom.modo, nome: SUS[tom.raiz] + (tom.modo === 'menor' ? 'm' : '') };
  m.analise.bpm = c.bpm || m.det.bpm;
  m.analise.batidas = c.bpm ? gradeBatidas(m.det, c.bpm) : m.det.batidas;
}
function corrigir(campo, valor) {
  if (!atual) return;
  atual.correcao = { ...(atual.correcao || {}), [campo]: valor };
  aplicarCorrecao(atual);
  atualizarLeituras();
  renderizarTextosAcordes();
  reiniciarMetro();
  fetch('/api/musicas/' + atual.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ correcao: atual.correcao }) });
}

// popover de tom
let tomEdit = null;
function abrirPop(id) {
  ['#pop-tom', '#pop-bpm'].forEach((p) => ($(p).hidden = p !== id || !$(p).hidden));
  if (id === '#pop-tom' && !$('#pop-tom').hidden) prepararPopTom();
  if (id === '#pop-bpm' && !$('#pop-bpm').hidden) prepararPopBpm();
}
function prepararPopTom() {
  tomEdit = { raiz: atual.analise.tom.raiz, modo: atual.analise.tom.modo };
  const box = $('#pop-notas');
  box.innerHTML = '';
  for (let r = 0; r < 12; r++) {
    const b = document.createElement('button');
    b.setAttribute('role', 'radio');
    b.textContent = nota(r, [1, 3, 8, 10].includes(r));
    b.onclick = () => { tomEdit.raiz = r; marcarPopTom(); corrigir('tom', { ...tomEdit }); };
    box.appendChild(b);
  }
  marcarPopTom();
  const d = atual.det.tom;
  const conf = d.confianca ?? 1;
  $('#pop-tom-info').textContent = `Detectado: ${nomeDe(d.raiz, d.modo)}` +
    (d.alternativa ? ` (pode ser ${nomeDe(d.alternativa.raiz, d.alternativa.modo)}, o tom relativo: mesmas notas, outro centro)` : conf >= 0.8 ? ', com alta confiança' : '') + '.';
}
function marcarPopTom() {
  [...$('#pop-notas').children].forEach((b, i) => b.setAttribute('aria-checked', i === tomEdit.raiz));
  document.querySelectorAll('.modo button').forEach((b) => b.setAttribute('aria-checked', b.dataset.modo === tomEdit.modo));
}
document.querySelectorAll('.modo button').forEach((b) => (b.onclick = () => { tomEdit.modo = b.dataset.modo; marcarPopTom(); corrigir('tom', { ...tomEdit }); }));
$('#btn-tom').onclick = (e) => { e.stopPropagation(); abrirPop('#pop-tom'); };
$('#tom-ok').onclick = () => ($('#pop-tom').hidden = true);
$('#tom-detectado').onclick = () => { corrigir('tom', null); prepararPopTom(); };
$('#alt-tom').onclick = () => { const a = atual.det.tom.alternativa; corrigir('tom', { raiz: a.raiz, modo: a.modo }); avisar(`Tom alterado para ${nomeDe(a.raiz, a.modo)}`, 2500); };

// popover de BPM
let taps = [];
function prepararPopBpm() {
  $('#bpm-input').value = fmtBpm(atual.analise.bpm).replace(',', '.');
  taps = [];
  $('#tap-info').textContent = 'ou aperte T no teclado';
  const d = atual.det;
  const conf = atual.analise.bpm_confianca ?? 1;
  $('#pop-bpm-info').textContent = `Detectado: ${fmtBpm(d.bpm)} BPM` + (d.candidatos.length ? `. Outras leituras possíveis: ${d.candidatos.map(fmtBpm).join(', ')}` : '') +
    (conf < 0.7 ? '. Confira tocando junto com o metrônomo.' : '.');
}
function setBpm(v) {
  v = Math.round(v * 10) / 10;
  if (!(v >= 30 && v <= 300)) return;
  $('#bpm-input').value = v;
  corrigir('bpm', Math.abs(v - atual.det.bpm) < 0.05 ? null : v);
}
$('#btn-bpm').onclick = (e) => { e.stopPropagation(); abrirPop('#pop-bpm'); };
$('#bpm-ok').onclick = () => ($('#pop-bpm').hidden = true);
$('#bpm-metade').onclick = () => setBpm(atual.analise.bpm / 2);
$('#bpm-dobro').onclick = () => setBpm(atual.analise.bpm * 2);
$('#bpm-input').onchange = (e) => setBpm(parseFloat(String(e.target.value).replace(',', '.')));
$('#bpm-detectado').onclick = () => { corrigir('bpm', null); prepararPopBpm(); };
$('#alt-bpm').onclick = () => { const v = atual.det.candidatos[0]; setBpm(v); avisar(`BPM alterado para ${fmtBpm(v)}`, 2500); };
function tap() {
  const t = performance.now() / 1000;
  if (taps.length && t - taps.at(-1) > 2) taps = [];
  taps.push(t);
  taps = taps.slice(-12);
  const b = $('#bpm-tap');
  b.classList.add('batida'); setTimeout(() => b.classList.remove('batida'), 90);
  if (taps.length < 4) { $('#tap-info').textContent = `continue tocando (${4 - taps.length})`; return; }
  const dif = taps.slice(1).map((x, i) => x - taps[i]);
  const bpm = 60 / (dif.reduce((s, x) => s + x, 0) / dif.length);
  // se o valor batido está perto do detectado (ou do dobro/metade), usa o detectado exato
  let final = bpm;
  const conhecidos = [atual.det.bpm, atual.det.bpm * 2, atual.det.bpm / 2, ...atual.det.candidatos];
  const perto = conhecidos.map((x) => [x, Math.abs(x - bpm) / bpm]).sort((p, q) => p[1] - q[1])[0];
  if (perto && perto[1] < 0.06) final = perto[0];
  $('#tap-info').textContent = `${taps.length} toques: ${bpm.toFixed(1)} BPM`;
  setBpm(final);
}
$('#bpm-tap').onclick = tap;
document.addEventListener('click', (e) => {
  if (!e.target.closest('.pop') && !e.target.closest('.ler-btn')) { $('#pop-tom').hidden = true; $('#pop-bpm').hidden = true; }
});

async function reanalisarAtual() {
  if (!atual) return;
  const r = await fetch(`/api/musicas/${atual.id}/reanalisar`, { method: 'POST' });
  if (!r.ok) return avisar((await r.json()).detail, 3500);
  $('#pop-tom').hidden = $('#pop-bpm').hidden = true;
  avisar('Analisando tom, BPM e acordes de novo…');
  const id = atual.id;
  const espera = setInterval(async () => {
    const m = await (await fetch('/api/musicas/' + id)).json();
    if (!m.reanalisando) { clearInterval(espera); if (atualId === id) { await abrir(id, true); avisar('Análise atualizada', 2500); } }
  }, 1500);
}
$('#tom-reanalisar').onclick = reanalisarAtual;
$('#bpm-reanalisar').onclick = reanalisarAtual;

// configurações
async function carregarConfig() {
  const c = await (await fetch('/api/config')).json();
  $('#cfg-bib').textContent = c.biblioteca;
  $('#cfg-saida').textContent = c.saida;
  const e = c.espaco || {};
  $('#cfg-bib-info').textContent = `Suas músicas ocupam ${String(c.tamanho_gb ?? 0).replace('.', ',')} GB. Este disco tem ${String(e.livre_gb ?? '?').replace('.', ',')} GB livres. Pode ser outro disco ou um HD externo.`;
  mostrarEspaco(e);
}
function mostrarEspaco(e) {
  if (!e || e.livre_gb == null) return;
  const el2 = $('#espaco');
  el2.textContent = `${String(e.livre_gb).replace('.', ',')} GB livres`;
  el2.classList.toggle('pouco', e.livre_gb < 3);
  el2.title = e.livre_gb < 3 ? 'Pouco espaço: mude a pasta da biblioteca em Configurações' : '';
}
async function escolherPasta(atualCaminho) {
  if (window.pywebview?.api?.escolher_pasta) return await window.pywebview.api.escolher_pasta();
  return prompt('Cole o caminho da pasta:', atualCaminho || '');
}
async function mudarConfig(campo) {
  const caminho = await escolherPasta($(campo === 'biblioteca' ? '#cfg-bib' : '#cfg-saida').textContent);
  if (!caminho) return;
  if (campo === 'biblioteca') avisar('Levando suas músicas para a pasta nova…');
  const r = await fetch('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ [campo]: caminho }) });
  const d = await r.json();
  if (!r.ok) return avisar(d.detail || 'Não consegui mudar a pasta', 5000);
  avisar(campo === 'biblioteca' ? 'Biblioteca movida' : 'Pasta de saída alterada', 2500);
  carregarConfig();
}
$('#btn-config').onclick = () => { $('#config').hidden = false; carregarConfig(); procurarAtualizacao(); };
$('#config-fechar').onclick = () => ($('#config').hidden = true);
$('#config').onclick = (e) => { if (e.target.id === 'config') $('#config').hidden = true; };
$('#cfg-bib-trocar').onclick = () => mudarConfig('biblioteca');
$('#cfg-saida-trocar').onclick = () => mudarConfig('saida');
$('#cfg-registros').onclick = () => fetch('/api/abrir-registros', { method: 'POST' });
$('#cfg-reanalisar').onclick = async () => {
  const r = await (await fetch('/api/reanalisar-todas', { method: 'POST' })).json();
  avisar(`Analisando ${r.total} música${r.total === 1 ? '' : 's'} de novo, em segundo plano`, 4000);
  $('#config').hidden = true;
};

// ---------------- carregar ----------------
function montarCanais(mix) {
  el.canais.innerHTML = '';
  canal = {};
  const tpl = $('#tpl-canal');
  for (const id of stems) {
    const n = tpl.content.firstElementChild.cloneNode(true);
    n.style.setProperty('--c', `var(--${TODAS[id].cor})`);
    n.querySelector('.canal-nome').textContent = nomeStem(id);
    const salvo = mix?.canais?.[id] || {};
    const c = (canal[id] = { vol: salvo.vol ?? 1, mudo: !!salvo.mudo, solo: !!salvo.solo, linha: n, canvas: n.querySelector('canvas') });
    const bm = n.querySelector('.m'), bs = n.querySelector('.s'), vol = n.querySelector('.canal-vol');
    vol.value = c.vol;
    bm.setAttribute('aria-pressed', c.mudo); bs.setAttribute('aria-pressed', c.solo);
    vol.setAttribute('aria-label', 'Volume ' + nomeStem(id));
    bm.setAttribute('aria-label', 'Mudo ' + nomeStem(id));
    bs.setAttribute('aria-label', 'Solo ' + nomeStem(id));
    bm.onclick = () => { c.mudo = !c.mudo; bm.setAttribute('aria-pressed', c.mudo); aplicarGanhos(); salvarMix(); };
    bs.onclick = () => { c.solo = !c.solo; bs.setAttribute('aria-pressed', c.solo); aplicarGanhos(); salvarMix(); };
    vol.oninput = () => { c.vol = +vol.value; aplicarGanhos(); salvarMix(); };
    vol.ondblclick = () => { vol.value = 1; c.vol = 1; aplicarGanhos(); salvarMix(); };
    ligarArraste(c.canvas);
    el.canais.appendChild(n);
  }
}

function ligarArraste(cv) {
  const tempoDe = (e) => ((e.clientX - cv.getBoundingClientRect().left) / cv.clientWidth) * duracao;
  cv.addEventListener('pointerdown', (e) => {
    if (!duracao) return;
    if (!e.shiftKey) return irPara(tempoDe(e));
    const a = tempoDe(e);
    loop.a = a; loop.b = a;
    cv.setPointerCapture(e.pointerId);
    const mov = (ev) => { const b = tempoDe(ev); loop.a = Math.min(a, b); loop.b = Math.max(a, b); desenharLoop(); };
    const fim = () => {
      cv.removeEventListener('pointermove', mov); cv.removeEventListener('pointerup', fim);
      if (loop.b - loop.a > 0.2) { loop.on = true; marcarLoop(); irPara(loop.a); } else { loop.a = loop.b = null; loop.on = false; marcarLoop(); }
    };
    cv.addEventListener('pointermove', mov); cv.addEventListener('pointerup', fim);
  });
}

function stemsDe(m) {
  if (m.stems?.length) return m.stems;
  if (m.status === 'pronto' && !m.escolha && !m.arquivo?.endsWith('.flac')) return SEIS; // músicas antigas
  if (m.arquivo && m.analise !== null && ['baixado', 'fila', 'processando', 'pronto', 'erro'].includes(m.status)) return ['original'];
  return [];
}

async function abrir(id, manterPosicao = false) {
  const pos = manterPosicao ? posicao() : 0;
  const estavaTocando = manterPosicao && tocando;
  if (tocando) pausar();
  atualId = id;
  renderLista();
  const m = await (await fetch('/api/musicas/' + id)).json();
  if (atualId !== id) return;
  atual = m;
  if (m.analise) aplicarCorrecao(m);
  const disponiveis = stemsDe(m);
  if (!disponiveis.length || !m.analise) { mostrarProcessando(m); return; }
  stems = disponiveis;
  el.vazio.hidden = true; el.proc.hidden = true; el.musica.hidden = false;
  $('#titulo').textContent = m.titulo;
  $('#info-dur').textContent = fmt(m.analise.duracao);
  const cc = $('#cab-capa');
  cc.hidden = !m.capa_existe;
  if (m.capa_existe) cc.src = '/capa/' + m.id;
  atualizarParcial(m);
  const separada = stems[0] !== 'original';
  const ocupada = ['fila', 'processando'].includes(m.status);
  $('#btn-separar').hidden = ocupada;
  $('#btn-separar').innerHTML = `${ICON('estudio')}${separada ? 'Separar de novo' : 'Separar faixas'}`;
  $('#btn-separar').className = separada ? 'sec' : 'pri';
  $('#btn-faixas').hidden = !separada;
  await garantirCtx();
  buffers = {}; picos = {};
  Object.values(ganhos).forEach((g) => g.disconnect());
  ganhos = {};
  montarCanais(m.mix);
  for (const s of stems) { ganhos[s] = ctx.createGain(); ganhos[s].connect(bus); }
  duracao = m.analise.duracao;
  inicioPos = pos;
  if (!manterPosicao) { loop.a = loop.b = null; loop.on = false; marcarLoop(); }
  metro = !!m.mix?.metro; $('#metro').setAttribute('aria-pressed', metro);
  setTempo(m.mix?.tempo ?? 1, false); setSemis(m.mix?.semis ?? 0, false);
  $('#tot').textContent = fmt(duracao);
  montarAcordes();
  atualizarLeituras();
  desenharTudo();
  avisar('Carregando as faixas…');
  await Promise.all(stems.map(async (s) => {
    const r = await fetch(`/audio/${id}/${s}?v=${m.stems ? m.stems.length : 6}`);
    if (!r.ok) return;
    const buf = await ctx.decodeAudioData(await r.arrayBuffer());
    if (atualId !== id) return;
    buffers[s] = buf;
    picos[s] = calcularPicos(buf);
    duracao = Math.max(duracao, buf.duration);
    canal[s]?.linha.classList.toggle('vazio-som', picos[s].maior < 0.01);
  }));
  if (atualId !== id) return;
  $('#tot').textContent = fmt(duracao);
  aplicarGanhos();
  desenharTudo();
  avisar('');
  if (estavaTocando) tocar();
}

function estimativa(m) {
  const passou = (Date.now() / 1000) - (m.inicio_proc || m.criado);
  if (m.progresso < 0.05 || passou < 5) return '';
  const resta = (passou / m.progresso) * (1 - m.progresso);
  return resta < 60 ? 'menos de 1 minuto' : `cerca de ${Math.round(resta / 60)} min`;
}

function atualizarParcial(m) {
  const box = $('#parcial');
  if (!['fila', 'processando'].includes(m.status)) { box.hidden = true; return; }
  box.hidden = false;
  $('#parcial-barra').style.width = Math.round(m.progresso * 100) + '%';
  const e = estimativa(m);
  const pct = Math.round(m.progresso * 100);
  $('#parcial-txt').textContent = m.status === 'fila' ? 'Na fila para separar. Enquanto isso, a música inteira já pode ser tocada.'
    : (m.stems || []).includes('vocals') ? `Voz e instrumental já estão prontos. Separando o resto: ${pct}%${e ? ', faltam ' + e : ''}.`
    : `Separando as faixas: ${pct}%${e ? ', faltam ' + e : ''}. A música inteira já pode ser tocada.`;
}

function mostrarProcessando(m) {
  el.vazio.hidden = true; el.musica.hidden = true; el.proc.hidden = false;
  $('#proc-titulo').textContent = m.titulo;
  const pc = $('#proc-capa');
  pc.hidden = !m.capa_existe;
  if (m.capa_existe) pc.src = '/capa/' + m.id;
  const baixando = ['resolvendo', 'aguardando', 'baixando', 'preparando'].includes(m.status) || (m.status === 'erro' && !m.arquivo);
  const etapas = baixando
    ? [['Procurando a música', m.fonte || '', 0, 0.01, 'resolvendo'], ['Baixando o áudio', '', 0.01, 0.02, 'baixando'], ['Lendo tom, BPM e acordes', '', 0.02, 0.03, 'preparando']]
    : m.plano || (m.qualidade === 'maxima'
      ? [['Isolando a voz', 'BS-RoFormer', 0, 0.47], ['Separando os instrumentos', 'Demucs', 0.47, 0.94], ['Lendo acordes, tom e BPM', '', 0.94, 1]]
      : [['Separando as faixas', 'Demucs', 0, 0.94], ['Lendo acordes, tom e BPM', '', 0.94, 1]]);
  const ordemDl = ['resolvendo', 'aguardando', 'baixando', 'preparando'];
  const ol = $('#etapas');
  ol.innerHTML = '';
  for (const [nome, det, ini, fim, st] of etapas) {
    const li = document.createElement('li');
    let feita, agora;
    if (baixando) {
      const i = ordemDl.indexOf(m.status), j = ordemDl.indexOf(st);
      feita = i > j && !(st === 'resolvendo' && m.status === 'aguardando' && false);
      agora = m.status === st || (st === 'baixando' && m.status === 'aguardando');
      if (st === 'resolvendo' && i >= 1) feita = true;
    } else {
      const proc = m.status === 'processando' || m.status === 'pronto';
      feita = proc && m.progresso >= fim; agora = m.status === 'processando' && m.progresso >= ini && m.progresso < fim;
    }
    li.className = feita ? 'feita' : agora ? 'agora' : '';
    li.innerHTML = `<span class="bola">${feita ? '✓' : ''}</span><span></span><small></small>`;
    li.children[1].textContent = nome;
    li.children[2].textContent = agora && !baixando ? Math.round(((m.progresso - ini) / (fim - ini)) * 100) + '%' : agora && st === 'baixando' && m.status === 'baixando' ? Math.round(m.progresso * 100) + '%' : det;
    ol.appendChild(li);
  }
  if (m.status === 'erro') {
    $('#proc-tempo').textContent = 'Não foi possível processar esta música: ' + (m.erro || 'erro desconhecido') + '. Confira se o arquivo abre normalmente e adicione de novo.';
    $('#proc-barra').style.width = '0%';
    $('#proc-dica').textContent = '';
    return;
  }
  const e = estimativa(m);
  $('#proc-tempo').textContent = m.status === 'fila' ? 'Na fila: começa assim que a música anterior terminar.'
    : m.status === 'baixando' ? `Baixando o áudio: ${Math.round(m.progresso * 100)}%.`
    : ['aguardando', 'resolvendo'].includes(m.status) ? 'Esperando o download começar.'
    : m.status === 'preparando' ? 'Quase lá: lendo tom, BPM e acordes da música inteira.'
    : e ? `Faltam ${e}.` : 'Preparando a IA…';
  $('#proc-barra').style.width = Math.round(m.progresso * 100) + '%';
  $('#proc-dica').textContent = baixando ? 'Quando terminar de baixar, a música abre aqui e você escolhe quais faixas separar.'
    : 'Assim que as primeiras faixas ficarem prontas, a música abre e você já pode tocar enquanto o resto termina.';
}

// ---------------- escolher faixas para separar ----------------
let escolhaPadrao = JSON.parse(localStorage.getItem('escolha') || '{"vocals":true,"instrumental":true}');
let autoSeparar = localStorage.getItem('autoSeparar') === '1';
let sepAlvo = null; // música (ou null = editar o padrão)
const PRESETS = {
  karaoke: { vocals: true, instrumental: true },
  base: { instrumental: true, drums: true, bass: true, instrumentos: true },
  tudo: { vocals: true, instrumental: true, drums: true, bass: true, instrumentos: true, individual: true },
};
function textoEscolha(e) {
  const ks = Object.keys(NOMES_ESCOLHA).filter((k) => e[k]);
  return ks.length ? ks.map((k) => NOMES_ESCOLHA[k] + (k === 'instrumentos' && e.individual ? ' (separados)' : '')).join(', ') : 'nenhuma';
}
function lerEscolha() {
  const e = {};
  document.querySelectorAll('#sep-modal input[data-k]').forEach((i) => (e[i.dataset.k] = i.checked));
  return e;
}
function marcarEscolha(e) {
  document.querySelectorAll('#sep-modal input[data-k]').forEach((i) => (i.checked = !!e[i.dataset.k]));
  atualizarInfoSeparar();
}
function atualizarInfoSeparar() {
  const e = lerEscolha();
  $('.sep-sub').classList.toggle('desligado', !e.instrumentos);
  const algum = ['vocals', 'instrumental', 'drums', 'bass', 'instrumentos'].some((k) => e[k]);
  const demucs = e.drums || e.bass || e.instrumentos;
  $('#sep-ok').disabled = !algum;
  document.querySelectorAll('.sep-atalhos .chip').forEach((c) => {
    const p = PRESETS[c.dataset.preset];
    c.setAttribute('aria-pressed', ['vocals', 'instrumental', 'drums', 'bass', 'instrumentos', 'individual'].every((k) => !!p[k] === !!e[k]));
  });
  let info = !algum ? 'Marque pelo menos uma faixa.'
    : qualidade === 'rapida' ? 'Vai rodar o Demucs uma vez (modo rápido).'
    : demucs ? 'Vai rodar o BS-RoFormer (voz) e o Demucs (instrumentos). Leva cerca do dobro de só voz e instrumental.'
    : 'Só voz e instrumental: roda apenas o BS-RoFormer, a opção mais rápida.';
  if (algum) info += ' No estúdio, o que você não marcou fica junto numa faixa "Resto da música", para dar para tocar completo.';
  $('#sep-info').textContent = info;
  marcarQualidade();
}
function abrirSeparar(m) {
  sepAlvo = m;
  const lote = Array.isArray(m);
  $('#sep-tit').textContent = lote ? `Separar ${m.length} músicas` : m ? 'Separar faixas' : 'Faixas padrão';
  $('#sep-musica').textContent = lote ? 'As mesmas faixas para todas as músicas baixadas.' : m ? m.titulo : 'Usadas quando "Separar automaticamente" estiver ligado.';
  $('#sep-ok').textContent = m ? 'Separar' : 'Salvar';
  marcarEscolha(!lote && m?.escolha && m.status === 'pronto' ? m.escolha : escolhaPadrao);
  $('#sep-modal').hidden = false;
}
function fecharSeparar() { $('#sep-modal').hidden = true; }
document.querySelectorAll('#sep-modal input[data-k]').forEach((i) => (i.onchange = atualizarInfoSeparar));
document.querySelectorAll('.sep-atalhos .chip').forEach((c) => (c.onclick = () => marcarEscolha(PRESETS[c.dataset.preset])));
$('#sep-fechar').onclick = fecharSeparar;
$('#sep-cancelar').onclick = fecharSeparar;
$('#sep-modal').onclick = (e) => { if (e.target.id === 'sep-modal') fecharSeparar(); };
$('#sep-ok').onclick = async () => {
  const e = lerEscolha();
  escolhaPadrao = e;
  localStorage.setItem('escolha', JSON.stringify(e));
  marcarPadrao();
  if (!sepAlvo) return fecharSeparar();
  if (Array.isArray(sepAlvo)) {
    for (const x of sepAlvo) await fetch(`/api/musicas/${x.id}/separar`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ escolha: e, qualidade }) });
    fecharSeparar();
    avisar(`${sepAlvo.length} músicas na fila para separar`, 3000);
    return atualizarLista();
  }
  const r = await fetch(`/api/musicas/${sepAlvo.id}/separar`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ escolha: e, qualidade }) });
  const d = await r.json();
  if (!r.ok) return avisar(d.detail || 'Não consegui começar a separação', 4000);
  fecharSeparar();
  avisar(`Separando: ${textoEscolha(e)}`, 3000);
  if (atualId === sepAlvo.id) { atual = { ...atual, ...d }; atualizarParcial(d); $('#btn-separar').hidden = true; }
  atualizarLista();
};
function marcarPadrao() {
  $('#padrao-txt').textContent = textoEscolha(escolhaPadrao);
  $('#auto-separar').checked = autoSeparar;
  $('#padrao-box').style.opacity = autoSeparar ? 1 : 0.55;
}
$('#auto-separar').onchange = (e) => { autoSeparar = e.target.checked; localStorage.setItem('autoSeparar', autoSeparar ? '1' : '0'); marcarPadrao(); };
$('#padrao-editar').onclick = () => abrirSeparar(null);
$('#btn-separar').onclick = () => { if (atual) abrirSeparar(atual); };
$('#separar-todas').onclick = () => abrirSeparar(musicas.filter((m) => m.status === 'baixado'));

// ---------------- atualização do app ----------------
let infoAtt = null;
async function procurarAtualizacao(forcar = false) {
  try {
    infoAtt = await (await fetch('/api/atualizacao' + (forcar ? '?forcar=1' : ''))).json();
  } catch { return; }
  $('#cfg-versao').textContent = `Versão instalada: ${infoAtt.local}` + (infoAtt.disponivel ? ` · nova versão ${infoAtt.versao} disponível` : infoAtt.erro ? ' · não consegui verificar agora' : ' · está na versão mais nova');
  $('#versao-txt').textContent = `SOMA Studios v${infoAtt.local}`;
  if (!infoAtt.disponivel) { $('#att').hidden = true; return; }
  $('#att').hidden = false;
  $('#att-tit').textContent = `Versão ${infoAtt.versao} disponível`;
  $('#att-txt').textContent = (infoAtt.notas || []).slice(0, 3).join(' · ') || 'Melhorias e correções.';
}
$('#att-btn').onclick = async () => {
  const r = await fetch('/api/atualizacao', { method: 'POST' });
  if (!r.ok) return avisar((await r.json()).detail || 'Não consegui atualizar agora', 4000);
  if (tocando) pausar();
  $('#att-btn').disabled = true;
  $('#att-barra').hidden = false;
  const t = setInterval(async () => {
    const e = (await (await fetch('/api/atualizacao')).json()).estado;
    $('#att-barra i').style.width = Math.round((e.progresso || 0) * 100) + '%';
    $('#att-txt').textContent = e.etapa || 'Baixando…';
    if (e.erro) { clearInterval(t); $('#att-txt').textContent = e.erro; $('#att-btn').disabled = false; $('#att-btn').textContent = 'Tentar de novo'; }
    else if (e.feito) {
      clearInterval(t);
      $('#att-tit').textContent = `Atualizado para a versão ${e.feito.versao}`;
      if (window.pywebview?.api?.reiniciar) { $('#att-txt').textContent = 'Reabrindo o app…'; setTimeout(() => window.pywebview.api.reiniciar(), 800); }
      else { $('#att-txt').textContent = 'Feche e abra o app para terminar.'; $('#att-btn').hidden = true; }
    }
  }, 700);
};
$('#cfg-procurar').onclick = async () => { $('#cfg-versao').textContent = 'Procurando…'; await procurarAtualizacao(true); if (!infoAtt?.disponivel) avisar('Você já está na versão mais nova', 2500); };
setTimeout(() => procurarAtualizacao(), 3000);
setInterval(() => procurarAtualizacao(), 2 * 3600 * 1000);

// ---------------- navegação ----------------
let pagina = 'importar';
function mostrarPagina(pg) {
  pagina = pg;
  ['importar', 'biblioteca', 'estudio'].forEach((p) => ($('#pg-' + p).hidden = p !== pg));
  document.querySelectorAll('.nav[data-pg]').forEach((b) => b.classList.toggle('ativo', b.dataset.pg === pg));
  if (pg === 'estudio') setTimeout(desenharTudo, 30);
  if (pg === 'biblioteca') renderBiblioteca();
}
document.querySelectorAll('.nav[data-pg]').forEach((b) => (b.onclick = () => mostrarPagina(b.dataset.pg)));
document.querySelectorAll('[data-ir]').forEach((b) => (b.onclick = () => mostrarPagina(b.dataset.ir)));
$('#nav-palco').onclick = () => {
  if (!atual || el.musica.hidden) { mostrarPagina('estudio'); return avisar('Abra uma música para usar o modo palco', 2500); }
  mostrarPagina('estudio');
  if (!document.body.classList.contains('palco-on')) alternarPalco();
};

// ---------------- capas ----------------
const CORES_CAPA = ['#2f27d8', '#f2b544', '#ef6a6f', '#6d8dff', '#3fd29b', '#c58bf2'];
function capaHTML(m, classe = 'capa') {
  if (m.capa) return `<img class="${classe}" src="/capa/${m.id}" alt="" loading="lazy">`;
  let h = 0;
  for (const c of m.titulo || '') h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const c1 = CORES_CAPA[h % 6], c2 = CORES_CAPA[(h >> 3) % 6];
  const ini = (m.titulo || '?').replace(/[^\p{L}\p{N} ]/gu, '').split(' ').filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
  return `<div class="${classe} capa-gerada" style="background:linear-gradient(135deg, ${c1}, ${c2})">${ini || '♪'}</div>`;
}

// ---------------- fila (importar) ----------------
let selecionado = null;
const vistosNaSessao = new Set();
const ICON = (n) => `<svg><use href="#i-${n}"/></svg>`;
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function fonteRotulo(m) {
  if (!m.origem) return 'Arquivo do computador';
  if (m.playlist) return `${m.fonte || 'Link'} · playlist ${m.playlist}`;
  if (m.fonte === 'Spotify') return 'Spotify → YouTube';
  if (m.origem.tipo === 'busca') return 'Busca no YouTube';
  return m.fonte || 'Link';
}

function pilula(m) {
  const pct = Math.round((m.progresso || 0) * 100);
  const barra = `<span class="pbar"><i style="width:${pct}%"></i></span>`;
  switch (m.status) {
    case 'resolvendo': return `<span class="pilula ativa">${ICON('espera')}Procurando a música</span>`;
    case 'aguardando': return `<span class="pilula">${ICON('espera')}Aguardando</span>`;
    case 'baixando': return `<span class="pilula ativa">${ICON('espera')}Baixando ${pct}% ${barra}</span>`;
    case 'preparando': return `<span class="pilula ativa">${ICON('espera')}Lendo tom e BPM</span>`;
    case 'baixado': return `<span class="pilula ok">${ICON('ok')}Baixada</span>`;
    case 'fila': return `<span class="pilula">${ICON('espera')}Na fila para separar</span>`;
    case 'processando': return `<span class="pilula ativa">${ICON('espera')}${m.stems ? 'Tocável · finalizando' : 'Separando faixas'} ${pct}% ${barra}</span>`;
    case 'pronto': return `<span class="pilula ok">${ICON('ok')}Separada${m.exportar?.length ? ': ' + m.exportar.filter((k) => NOMES_ESCOLHA[k] || k === 'guitar').map((k) => NOMES_ESCOLHA[k] || 'Instrumentos').filter((v, i, s) => s.indexOf(v) === i).join(', ') : ''}</span>`;
    case 'erro': return `<span class="pilula falha">${ICON('alerta')}Falha</span>`;
  }
  return '';
}

function metaLinha(m) {
  const partes = [];
  if (m.duracao) partes.push(fmt(m.duracao));
  if (m.tom) partes.push('Tom ' + m.tom);
  if (m.bpm) partes.push(fmtBpm(m.bpm) + ' BPM');
  if (m.versao?.canal && m.origem && m.origem.tipo !== 'youtube') partes.push('via ' + m.versao.canal);
  return partes.length ? `${ICON('info')}${partes.map(esc).join(' <i>·</i> ')}` : '';
}

function naFila(m) {
  return m.status !== 'pronto' || vistosNaSessao.has(m.id) || Date.now() / 1000 - m.criado < 7200;
}

function renderFila() {
  const itens = musicas.filter(naFila);
  const box = $('#fila');
  $('#fila-total').textContent = itens.length ? `${itens.length} ${itens.length === 1 ? 'item' : 'itens'}` : '';
  if (!itens.length) box.innerHTML = '<p class="fila-vazia">Nada na fila. Cole links acima ou arraste arquivos de áudio ou vídeo.</p>';
  else {
    box.innerHTML = '';
    for (const m of itens) {
      const d = document.createElement('div');
      d.className = 'item-fila' + (m.id === selecionado ? ' sel' : '');
      d.tabIndex = 0;
      const podeTrocar = (m.alternativas || []).length > 1 && !['processando', 'baixando', 'resolvendo'].includes(m.status);
      const tocavel = stemsDe(m).length > 0;
      d.innerHTML = `${capaHTML(m)}
        <div class="it-meio">
          <span class="it-fonte">${esc(fonteRotulo(m))}</span>
          <span class="it-titulo">${esc(m.titulo)}</span>
          <span class="it-meta">${metaLinha(m)}</span>
          ${pilula(m)}
          ${m.status === 'erro' ? `<span class="it-erro">${esc(m.erro || '')}</span>` : ''}
          ${m.status === 'baixado' ? `<button class="pri peq it-acao-txt" data-a="separar">${ICON('estudio')}Separar faixas</button>` : ''}
        </div>
        <div class="it-acoes">
          <button class="mini-ico" data-a="remover" title="Remover" aria-label="Remover">${ICON('x')}</button>
          ${m.status === 'erro' ? `<button class="mini-ico" data-a="repetir" title="Tentar de novo" aria-label="Tentar de novo">${ICON('baixar')}</button>`
            : `<button class="mini-ico" data-a="trocar" title="Trocar a versão do YouTube" aria-label="Trocar versão" ${podeTrocar ? '' : 'disabled'}>${ICON('trocar')}</button>`}
          <button class="mini-ico cheio" data-a="abrir" title="Abrir no estúdio" aria-label="Abrir no estúdio" ${tocavel ? '' : 'disabled'}>${ICON('play')}</button>
        </div>`;
      d.onclick = (e) => {
        const a = e.target.closest('[data-a]')?.dataset.a;
        if (a === 'remover') return remover(m);
        if (a === 'repetir') return fetch(`/api/musicas/${m.id}/tentar-de-novo`, { method: 'POST' }).then(atualizarLista);
        if (a === 'abrir') { mostrarPagina('estudio'); return abrir(m.id); }
        if (a === 'separar') return abrirSeparar(m);
        selecionado = m.id;
        renderFila();
        if (a === 'trocar') $('#det-alts').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      };
      d.ondblclick = () => { if (tocavel) { mostrarPagina('estudio'); abrir(m.id); } };
      box.appendChild(d);
    }
  }
  renderDetalhe();
  renderBarra();
}

function renderDetalhe() {
  const m = musicas.find((x) => x.id === selecionado);
  $('#detalhe').hidden = !m;
  if (!m) return;
  $('#det-titulo').textContent = m.titulo;
  $('#det-versao').textContent = m.versao ? `Versão usada: ${m.versao.titulo} (${m.versao.canal}${m.versao.duracao ? ', ' + fmt(m.versao.duracao) : ''})` : fonteRotulo(m);
  const alts = m.alternativas || [];
  const box = $('#det-alts');
  box.innerHTML = alts.length > 1 ? '<p class="grupo" style="margin:14px 0 4px">Outras versões no YouTube</p>' : '';
  for (const a of alts) {
    const b = document.createElement('button');
    const usada = m.url_audio === a.url;
    b.className = 'alt' + (usada ? ' usada' : '');
    b.innerHTML = `<b>${esc(a.titulo)}</b><span>${esc(a.canal)}${a.duracao ? ' · ' + fmt(a.duracao) : ''}${usada ? ' · em uso' : ''}</span>`;
    b.disabled = usada || ['processando', 'baixando'].includes(m.status);
    b.onclick = async () => {
      const r = await fetch(`/api/musicas/${m.id}/versao`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: a.url }) });
      if (!r.ok) return avisar((await r.json()).detail, 3500);
      if (atualId === m.id) { pausar(); atualId = null; atual = null; el.musica.hidden = true; el.vazio.hidden = false; }
      avisar('Versão trocada. Baixando e separando de novo…', 3000);
      atualizarLista();
    };
    box.appendChild(b);
  }
}

let pausado = false;
function renderBarra() {
  const ativos = musicas.filter((m) => !['pronto', 'erro', 'baixado'].includes(m.status));
  const baixadas = musicas.filter((m) => m.status === 'baixado');
  const prontos = musicas.filter((m) => naFila(m) && m.status === 'pronto').length;
  const falhas = musicas.filter((m) => m.status === 'erro').length;
  $('#barra-txt').textContent = pausado ? 'Fila pausada.' : ativos.length ? 'Trabalhando na sua fila.' : prontos ? 'Fila concluída.' : 'Nenhuma música na fila.';
  $('#barra-sub').textContent = [prontos && `${prontos} ${prontos === 1 ? 'concluída' : 'concluídas'}`, baixadas.length && `${baixadas.length} ${baixadas.length === 1 ? 'baixada esperando separação' : 'baixadas esperando separação'}`, ativos.length && `${ativos.length} ${ativos.length === 1 ? 'pendente' : 'pendentes'}`, falhas && `${falhas} com falha`].filter(Boolean).join(' · ');
  $('#btn-retomar').disabled = !pausado;
  $('#btn-pausar').disabled = pausado || !ativos.length;
  const bt = $('#separar-todas');
  bt.hidden = baixadas.length < 2;
  bt.textContent = `Separar todas (${baixadas.length})`;
  const c = $('#cont-fila');
  c.hidden = !ativos.length;
  c.textContent = ativos.length;
}

async function remover(m) {
  if (m.status === 'processando') return avisar('Espere esta música terminar de separar para remover', 3000);
  if (m.status === 'pronto' && !confirm(`Apagar "${m.titulo}" e todas as faixas dela?`)) return;
  const r = await fetch('/api/musicas/' + m.id, { method: 'DELETE' });
  if (!r.ok) return avisar((await r.json()).detail || 'Não foi possível remover', 3500);
  if (atualId === m.id) { if (tocando) pausar(); atualId = null; atual = null; duracao = 0; el.musica.hidden = true; el.proc.hidden = true; el.vazio.hidden = false; }
  if (selecionado === m.id) selecionado = null;
  atualizarLista();
}

// ---------------- biblioteca ----------------
function renderLista() { renderBiblioteca(); }
// filtros: tom (com tons compatíveis da roda de Camelot) e faixa de BPM
const filtros = JSON.parse(localStorage.getItem('filtros') || '{}');
const FAIXAS_BPM = [[60, 90, 'Lentas'], [90, 110, '90–110'], [110, 120, '110–120'], [120, 130, '120–130'], [130, 140, '130–140'], [140, 180, '140+']];
function camelotNum(raiz, modo) { const c = camelot(raiz, modo); return [parseInt(c), c.slice(-1)]; }
function tomCompativel(raiz, modo, alvoRaiz, alvoModo, compat) {
  if (raiz == null) return false;
  if (raiz === alvoRaiz && modo === alvoModo) return true;
  if (!compat) return false;
  const [n, l] = camelotNum(raiz, modo), [na, la] = camelotNum(alvoRaiz, alvoModo);
  const dist = Math.min((n - na + 12) % 12, (na - n + 12) % 12);
  return (l === la && dist === 1) || (l !== la && dist === 0); // vizinhos na roda ou relativo maior/menor
}
function bpmNaFaixa(bpm, min, max, dobro) {
  if (!bpm) return false;
  const cands = dobro ? [bpm, bpm / 2, bpm * 2] : [bpm];
  return cands.some((b) => (min == null || b >= min - 0.05) && (max == null || b <= max + 0.05));
}
function montarFiltros() {
  const sel = $('#f-tom');
  for (const modo of ['maior', 'menor']) {
    const g = document.createElement('optgroup');
    g.label = modo === 'maior' ? 'Maiores' : 'Menores';
    for (let r = 0; r < 12; r++) {
      const o = document.createElement('option');
      o.value = `${r}:${modo}`;
      o.textContent = `${nomeDe(r, modo)}  ·  ${camelot(r, modo)}`;
      g.appendChild(o);
    }
    sel.appendChild(g);
  }
  sel.value = filtros.tom || '';
  $('#f-compat').checked = !!filtros.compat;
  $('#f-bpm-min').value = filtros.min ?? '';
  $('#f-bpm-max').value = filtros.max ?? '';
  $('#f-dobro').checked = !!filtros.dobro;
  const box = $('#atalhos-bpm');
  for (const [mi, ma, rot] of FAIXAS_BPM) {
    const b = document.createElement('button');
    b.className = 'chip';
    b.textContent = rot;
    b.dataset.min = mi; b.dataset.max = ma;
    b.onclick = () => {
      const ativo = filtros.min === mi && filtros.max === ma;
      $('#f-bpm-min').value = ativo ? '' : mi;
      $('#f-bpm-max').value = ativo ? '' : ma;
      lerFiltros();
    };
    box.appendChild(b);
  }
  ['#f-tom', '#f-compat', '#f-dobro'].forEach((s) => ($(s).onchange = lerFiltros));
  ['#f-bpm-min', '#f-bpm-max'].forEach((s) => ($(s).oninput = lerFiltros));
  $('#f-limpar').onclick = () => {
    $('#f-tom').value = ''; $('#f-bpm-min').value = ''; $('#f-bpm-max').value = '';
    $('#f-compat').checked = false; $('#f-dobro').checked = false; $('#busca').value = '';
    lerFiltros();
  };
}
function lerFiltros() {
  const num = (s) => { const v = parseFloat($(s).value); return Number.isFinite(v) ? v : null; };
  filtros.tom = $('#f-tom').value;
  filtros.compat = $('#f-compat').checked;
  filtros.min = num('#f-bpm-min');
  filtros.max = num('#f-bpm-max');
  filtros.dobro = $('#f-dobro').checked;
  if (filtros.min != null && filtros.max != null && filtros.min > filtros.max) [filtros.min, filtros.max] = [filtros.max, filtros.min];
  localStorage.setItem('filtros', JSON.stringify(filtros));
  renderBiblioteca();
}

function renderBiblioteca() {
  const filtro = ($('#busca').value || '').toLowerCase().trim();
  const prontas = musicas.filter((m) => stemsDe(m).length || (m.arquivo && ['baixado', 'fila', 'processando', 'pronto'].includes(m.status)));
  const [alvoR, alvoM] = filtros.tom ? [parseInt(filtros.tom), filtros.tom.split(':')[1]] : [null, null];
  const temBpm = filtros.min != null || filtros.max != null;
  const lista = prontas.filter((m) => {
    if (filtro && !`${m.titulo} ${m.tom || ''} ${m.bpm ? fmtBpm(m.bpm) + ' bpm' : ''}`.toLowerCase().includes(filtro)) return false;
    if (alvoR != null && !tomCompativel(m.tom_raiz, m.tom_modo, alvoR, alvoM, filtros.compat)) return false;
    if (temBpm && !bpmNaFaixa(m.bpm, filtros.min, filtros.max, filtros.dobro)) return false;
    return true;
  });
  const ordem = $('#ordem').value;
  const cmp = {
    recentes: (x, y) => y.criado - x.criado,
    nome: (x, y) => x.titulo.localeCompare(y.titulo, 'pt-BR'),
    bpm: (x, y) => (x.bpm || 999) - (y.bpm || 999),
    tom: (x, y) => (x.tom_raiz == null ? 99 : parseInt(camelot(x.tom_raiz, x.tom_modo))) - (y.tom_raiz == null ? 99 : parseInt(camelot(y.tom_raiz, y.tom_modo))) || (x.tom_modo || '').localeCompare(y.tom_modo || ''),
  }[ordem];
  if (cmp) lista.sort(cmp);
  // com filtro e ordem "Recentes": mesmo tom primeiro, depois BPM mais perto do centro da faixa
  if ((alvoR != null || temBpm) && ordem === 'recentes') {
    const centro = temBpm ? ((filtros.min ?? filtros.max) + (filtros.max ?? filtros.min)) / 2 : 0;
    lista.sort((a, b) => {
      const ta = a.tom_raiz === alvoR && a.tom_modo === alvoM ? 0 : 1, tb = b.tom_raiz === alvoR && b.tom_modo === alvoM ? 0 : 1;
      return ta - tb || (temBpm ? Math.abs((a.bpm || 0) - centro) - Math.abs((b.bpm || 0) - centro) : 0);
    });
  }
  document.querySelectorAll('#atalhos-bpm .chip').forEach((b) => b.setAttribute('aria-pressed', +b.dataset.min === filtros.min && +b.dataset.max === filtros.max));
  const ativos = filtro || alvoR != null || temBpm;
  $('#f-limpar').hidden = !ativos;
  $('#bib-sub').textContent = !prontas.length ? 'Suas músicas aparecem aqui.'
    : ativos ? `${lista.length} de ${prontas.length} ${prontas.length === 1 ? 'música' : 'músicas'} com esses filtros.`
    : `${prontas.length} ${prontas.length === 1 ? 'música' : 'músicas'}.`;
  if (!prontas.length) { el.lista.innerHTML = '<p class="lista-vazia">Ainda não há músicas. Importe uma na página Importar.</p>'; return; }
  if (!lista.length) { el.lista.innerHTML = '<p class="lista-vazia">Nenhuma música com esses filtros. Tente ativar "Incluir tons compatíveis" ou "Contar metade e dobro".</p>'; return; }
  el.lista.innerHTML = '';
  for (const m of lista) {
    const b = document.createElement('button');
    b.className = 'bib-card' + (m.id === atualId ? ' atual' : '');
    const [tomNome, cam] = (m.tom || '').split(' (');
    const tomExato = alvoR != null && m.tom_raiz === alvoR && m.tom_modo === alvoM;
    b.innerHTML = `${capaHTML(m)}<b>${esc(m.titulo)}</b><div class="bib-tags">
      ${tomNome ? `<span class="tag${tomExato ? ' bate' : ''}">${esc(tomNome)}</span>` : ''}${cam ? `<span class="tag cam">${esc(cam.replace(')', ''))}</span>` : ''}
      ${m.bpm ? `<span class="tag${temBpm ? ' bate' : ''}">${fmtBpm(m.bpm)} BPM</span>` : ''}${m.duracao ? `<span class="tag">${fmt(m.duracao)}</span>` : ''}
      ${m.status === 'baixado' ? '<span class="tag nao">Não separada</span>' : ['fila', 'processando'].includes(m.status) ? '<span class="tag">Separando…</span>' : ''}</div>`;
    b.onclick = () => { mostrarPagina('estudio'); abrir(m.id); };
    el.lista.appendChild(b);
  }
}

async function atualizarLista() {
  try {
    const antes = new Map(musicas.map((m) => [m.id, m]));
    musicas = await (await fetch('/api/musicas')).json();
    musicas.forEach((m) => { if (m.status !== 'pronto') vistosNaSessao.add(m.id); });
    renderFila();
    if (pagina === 'biblioteca') renderBiblioteca();
    const a = musicas.find((m) => m.id === atualId);
    if (!a) return;
    const ant = antes.get(a.id);
    if (!el.proc.hidden) {
      if (stemsDe(a).length) abrir(a.id);
      else mostrarProcessando(a);
    } else if (!el.musica.hidden) {
      const novos = stemsDe(a);
      if (a.status === 'pronto' && ant && ant.status !== 'pronto') { abrir(a.id, true); avisar('Faixas separadas e prontas', 3000); }
      else if (novos.join() !== stems.join() && novos.length) abrir(a.id, true);
      else { atualizarParcial(a); $('#btn-separar').hidden = ['fila', 'processando'].includes(a.status); }
    }
  } catch {}
}
setInterval(atualizarLista, 1500);

async function enviar(arquivos) {
  for (const f of arquivos) {
    const fd = new FormData();
    fd.append('arquivo', f);
    fd.append('qualidade', qualidade);
    fd.append('auto_separar', autoSeparar ? '1' : '');
    fd.append('escolha', JSON.stringify(escolhaPadrao));
    avisar(`Adicionando ${f.name}…`);
    const r = await fetch('/api/musicas', { method: 'POST', body: fd });
    const m = await r.json();
    if (!r.ok) { avisar(m.detail || 'Não consegui adicionar a música', 7000); return; }
    musicas.unshift(m);
    vistosNaSessao.add(m.id);
    selecionado = m.id;
    renderFila();
  }
  avisar('');
  mostrarPagina('importar');
}

async function adicionarLinks() {
  const linhas = $('#links').value.split('\n').map((l) => l.trim()).filter(Boolean);
  if (!linhas.length) return avisar('Cole um link ou digite o nome de uma música', 2500);
  $('#btn-adicionar').disabled = true;
  let ok = 0;
  for (const texto of linhas) {
    const r = await fetch('/api/importar', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ texto, qualidade, auto_separar: autoSeparar, escolha: escolhaPadrao }) });
    const m = await r.json();
    if (!r.ok) { avisar(m.detail || 'Não consegui adicionar', 6000); break; }
    vistosNaSessao.add(m.id);
    musicas.unshift(m);
    ok++;
  }
  $('#btn-adicionar').disabled = false;
  if (ok) { $('#links').value = ''; avisar(`${ok} ${ok === 1 ? 'música adicionada' : 'músicas adicionadas'} à fila`, 2500); }
  renderFila();
}
$('#btn-adicionar').onclick = adicionarLinks;
$('#links').addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) adicionarLinks(); });

async function definirPausa(p) {
  const r = await (await fetch('/api/fila/pausar', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pausado: p }) })).json();
  pausado = r.pausado;
  renderBarra();
  avisar(pausado ? 'Fila pausada. O que já começou termina; nada novo começa.' : 'Fila retomada', 3000);
}
$('#btn-pausar').onclick = () => definirPausa(true);
$('#btn-retomar').onclick = () => definirPausa(false);

// ---------------- salvar ----------------
async function salvarMixArquivo() {
  if (!duracao) return;
  avisar('Gerando o mix com o tom e a velocidade atuais…');
  const sr = 44100;
  const off = new OfflineAudioContext(2, Math.ceil((duracao / tempo) * sr) + sr, sr);
  const mbus = off.createGain();
  let destino = off.destination;
  if (temST && !(tempo === 1 && semis === 0)) {
    await SoundTouchNode.register(off, '/static/soundtouch-processor.js');
    const n = new SoundTouchNode({ context: off });
    n.playbackRate.value = tempo;
    n.pitchSemitones.value = semis;
    n.connect(off.destination);
    destino = n;
  }
  mbus.gain.value = +$('#master').value;
  mbus.connect(destino);
  const algumSolo = stems.some((s) => canal[s]?.solo);
  for (const s of stems) {
    const c = canal[s];
    if (!buffers[s] || c.mudo || (algumSolo && !c.solo)) continue;
    const src = off.createBufferSource();
    src.buffer = buffers[s];
    src.playbackRate.value = tempo;
    const g = off.createGain(); g.gain.value = c.vol;
    src.connect(g).connect(mbus);
    src.start(0);
  }
  const res = await off.startRendering();
  const partes = [];
  if (tempo !== 1) partes.push(`velocidade ${Math.round(tempo * 100)}%`);
  const calados = stems.filter((s) => canal[s].mudo || (algumSolo && !canal[s].solo)).map((s) => 'sem ' + TODAS[s].nome.toLowerCase());
  partes.push(...calados);
  const fd = new FormData();
  fd.append('arquivo', wav(res), 'mix.wav');
  fd.append('semis', semis);
  fd.append('tempo', tempo);
  fd.append('descricao', partes.join(', '));
  const r = await fetch(`/api/musicas/${atual.id}/salvar-mix`, { method: 'POST', body: fd });
  if (!r.ok) throw new Error((await r.json()).detail || 'falha ao salvar');
  avisar('Mix salvo, com BPM e tom gravados no arquivo', 3500);
}

function wav(buf) {
  const nc = buf.numberOfChannels, sr = buf.sampleRate;
  const ch = [...Array(nc)].map((_, i) => buf.getChannelData(i));
  let fim = buf.length;
  while (fim > 0 && ch.every((c) => Math.abs(c[fim - 1]) < 1e-4)) fim--;
  const dv = new DataView(new ArrayBuffer(44 + fim * nc * 2));
  const str = (o, s) => [...s].forEach((c, i) => dv.setUint8(o + i, c.charCodeAt(0)));
  str(0, 'RIFF'); dv.setUint32(4, 36 + fim * nc * 2, true); str(8, 'WAVEfmt ');
  dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, nc, true);
  dv.setUint32(24, sr, true); dv.setUint32(28, sr * nc * 2, true); dv.setUint16(32, nc * 2, true);
  dv.setUint16(34, 16, true); str(36, 'data'); dv.setUint32(40, fim * nc * 2, true);
  let o = 44;
  for (let i = 0; i < fim; i++) for (let c = 0; c < nc; c++) {
    const v = Math.max(-1, Math.min(1, ch[c][i]));
    dv.setInt16(o, v < 0 ? v * 0x8000 : v * 0x7fff, true); o += 2;
  }
  return new Blob([dv], { type: 'audio/wav' });
}

// ---------------- interface ----------------
let avisoTimer;
function avisar(txt, ms) {
  const a = $('#aviso');
  clearTimeout(avisoTimer);
  a.hidden = !txt;
  a.textContent = txt;
  if (txt && ms) avisoTimer = setTimeout(() => (a.hidden = true), ms);
}
function marcarLoop() {
  $('#loop-on').setAttribute('aria-pressed', loop.on);
  $('#loop-a').classList.toggle('marcado', loop.a != null);
  $('#loop-b').classList.toggle('marcado', loop.b != null);
  desenharLoop();
}
function marcarInstrumento() {
  document.querySelectorAll('.instr button').forEach((b) => b.setAttribute('aria-checked', b.dataset.instr === instrumento));
  ultimoDiagrama = null;
  acordeIdx = -2;
  atualizarAcordeAtual(posicao());
}

qualidade = localStorage.getItem('qualidade') || 'maxima';
function marcarQualidade() { document.querySelectorAll('.selecao button').forEach((x) => x.setAttribute('aria-checked', x.dataset.q === qualidade)); }
document.querySelectorAll('.selecao button').forEach((b) => (b.onclick = () => { qualidade = b.dataset.q; localStorage.setItem('qualidade', qualidade); marcarQualidade(); if (!$('#sep-modal').hidden) atualizarInfoSeparar(); }));
marcarQualidade();
document.querySelectorAll('.instr button').forEach((b) => (b.onclick = () => {
  instrumento = b.dataset.instr;
  localStorage.setItem('instrumento', instrumento);
  marcarInstrumento();
}));
const zona = $('#soltar'), inp = $('#arquivo');
inp.onchange = () => { if (inp.files.length) enviar([...inp.files]); inp.value = ''; };
['dragenter', 'dragover'].forEach((ev) => document.addEventListener(ev, (e) => { e.preventDefault(); zona.classList.add('sobre'); }));
['dragleave', 'drop'].forEach((ev) => document.addEventListener(ev, (e) => { e.preventDefault(); zona.classList.remove('sobre'); }));
document.addEventListener('drop', (e) => { const fs = [...e.dataTransfer.files]; if (fs.length) enviar(fs); });
$('#busca').oninput = renderBiblioteca;
$('#ordem').value = localStorage.getItem('ordem') || 'recentes';
$('#ordem').onchange = (e) => { localStorage.setItem('ordem', e.target.value); renderBiblioteca(); };
function alternarPalco() {
  const on = document.body.classList.toggle('palco-on');
  $('#ampliar').setAttribute('aria-pressed', on);
  $('#ampliar').textContent = on ? 'Sair do modo palco' : 'Modo palco';
  ultimoDiagrama = null; acordeIdx = -2;
  setTimeout(() => { montarAcordes(); desenharTudo(); atualizarAcordeAtual(posicao()); }, 30);
}
$('#sair-palco').onclick = alternarPalco;
$('#ampliar').onclick = alternarPalco;

$('#btn-play').onclick = async () => { await garantirCtx(); if (ctx.state === 'suspended') await ctx.resume(); tocando ? pausar() : tocar(contagem); };
$('#btn-inicio').onclick = () => irPara(loop.on && loop.a != null ? loop.a : 0);
$('#tom-menos').onclick = () => setSemis(semis - 1);
$('#tom-mais').onclick = () => setSemis(semis + 1);
$('#vel').oninput = (e) => setTempo(+e.target.value / 100);
$('#vel').ondblclick = () => setTempo(1);
$('#master').oninput = (e) => master && master.gain.setTargetAtTime(+e.target.value, ctx.currentTime, 0.02);
$('#btn-reset').onclick = () => { setTempo(1); setSemis(0); };
function marcarContagem() { $('#contagem').setAttribute('aria-pressed', contagem); }
$('#contagem').onclick = () => { contagem = !contagem; localStorage.setItem('contagem', contagem ? '1' : '0'); marcarContagem(); };
marcarContagem();
$('#metro').onclick = () => { metro = !metro; $('#metro').setAttribute('aria-pressed', metro); reiniciarMetro(); salvarMix(); };
$('#loop-a').onclick = () => { loop.a = posicao(); if (loop.b != null && loop.b <= loop.a) loop.b = null; marcarLoop(); };
$('#loop-b').onclick = () => { const t = posicao(); if (loop.a == null) loop.a = 0; if (t > loop.a) { loop.b = t; loop.on = true; } marcarLoop(); };
$('#loop-on').onclick = () => {
  if (loop.a == null || loop.b == null) return avisar('Marque A e B, ou segure Shift e arraste em cima da onda', 3000);
  loop.on = !loop.on; marcarLoop();
};
$('#btn-faixas').onclick = async () => {
  if (!atual) return;
  const r = await fetch(`/api/musicas/${atual.id}/salvar-faixas`, { method: 'POST' });
  avisar(r.ok ? 'Faixas salvas em WAV com BPM e tom, mais o MIDI dos acordes' : 'Não consegui salvar as faixas: ' + ((await r.json()).detail || ''), 4000);
};
$('#btn-mix').onclick = () => salvarMixArquivo().catch((e) => avisar('Não consegui salvar o mix: ' + e.message, 4000));
$('#btn-apagar').onclick = () => { if (atual) remover({ ...atual, status: 'pronto' }); };
$('#titulo').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); e.target.blur(); } });
$('#titulo').addEventListener('blur', async (e) => {
  const t = e.target.textContent.trim();
  if (!atual || !t || t === atual.titulo) return;
  atual.titulo = t;
  await fetch('/api/musicas/' + atual.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ titulo: t }) });
  atualizarLista();
});
el.regua.addEventListener('pointerdown', (e) => {
  const r = el.regua.getBoundingClientRect();
  irPara(((e.clientX - r.left) / r.width) * duracao);
});

document.addEventListener('keydown', (e) => {
  const tg = e.target;
  if (e.key === 'Escape' && !$('#config').hidden) { $('#config').hidden = true; return; }
  if (e.key === 'Escape' && !$('#sep-modal').hidden) { fecharSeparar(); return; }
  if (!$('#sep-modal').hidden) return;
  if (tg.isContentEditable || (tg.tagName === 'INPUT' && tg.type !== 'range')) return;
  if (el.musica.hidden) return;
  if (e.code === 'Space') { e.preventDefault(); $('#btn-play').click(); }
  else if (e.key === 'ArrowRight' && !e.shiftKey) { e.preventDefault(); irPara(posicao() + 5); }
  else if (e.key === 'ArrowLeft' && !e.shiftKey) { e.preventDefault(); irPara(posicao() - 5); }
  else if ((e.key === 't' || e.key === 'T') && !$('#pop-bpm').hidden) tap();
  else if (e.key === 'Escape' && (!$('#pop-bpm').hidden || !$('#pop-tom').hidden)) { $('#pop-bpm').hidden = true; $('#pop-tom').hidden = true; }
  else if (e.key === 'p' || e.key === 'P') alternarPalco();
  else if (e.key === 'Escape' && document.body.classList.contains('palco-on')) alternarPalco();
  else if (e.key === 'ArrowUp' && e.shiftKey) { e.preventDefault(); setSemis(semis + 1); }
  else if (e.key === 'ArrowDown' && e.shiftKey) { e.preventDefault(); setSemis(semis - 1); }
});

let rz;
window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(desenharTudo, 120); });

marcarInstrumento();
montarFiltros();
marcarPadrao();
fetch('/api/status').then((r) => r.json()).then((s) => { $('#dispositivo').textContent = s.dispositivo; mostrarEspaco(s.espaco); pausado = s.pausado; renderBarra(); if (s.biblioteca_faltando) avisar(`O disco da biblioteca não está conectado (${s.biblioteca_faltando}). Conecte o HD e abra o app de novo.`, 9000); });
atualizarLista();
