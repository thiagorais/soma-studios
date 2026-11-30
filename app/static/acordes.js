// Diagramas de acorde: violão (shapes abertos + pestana) e piano.
export const SUS = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const BEM = { Db: 'C#', Eb: 'D#', Gb: 'F#', Ab: 'G#', Bb: 'A#' };

export const INTERVALOS = {
  '': [0, 4, 7], m: [0, 3, 7], 7: [0, 4, 7, 10], m7: [0, 3, 7, 10],
  maj7: [0, 4, 7, 11], sus4: [0, 5, 7], dim: [0, 3, 6],
};

// cordas: Mi grave, Lá, Ré, Sol, Si, Mi agudo. -1 = não tocar
const ABERTOS = {
  C: 'x32010', A: 'x02220', G: '320003', E: '022100', D: 'xx0232',
  Am: 'x02210', Em: '022000', Dm: 'xx0231',
  A7: 'x02020', E7: '020100', D7: 'xx0212', G7: '320001', C7: 'x32310', B7: 'x21202',
  Am7: 'x02010', Em7: '022030', Dm7: 'xx0211',
  Cmaj7: 'x32000', Fmaj7: 'xx3210', Amaj7: 'x02120', Dmaj7: 'xx0222', Gmaj7: '320002', Emaj7: '021100',
  Asus4: 'x02230', Dsus4: 'xx0233', Esus4: '022200',
};
const FORMA_E = {
  '': [0, 2, 2, 1, 0, 0], m: [0, 2, 2, 0, 0, 0], 7: [0, 2, 0, 1, 0, 0], m7: [0, 2, 0, 0, 0, 0],
  maj7: [0, -1, 1, 1, 0, -1], sus4: [0, 2, 2, 2, 0, 0], dim: [0, 1, 2, 0, -1, -1],
};
const FORMA_A = {
  '': [-1, 0, 2, 2, 2, 0], m: [-1, 0, 2, 2, 1, 0], 7: [-1, 0, 2, 0, 2, 0], m7: [-1, 0, 2, 0, 1, 0],
  maj7: [-1, 0, 2, 1, 2, 0], sus4: [-1, 0, 2, 2, 3, 0], dim: [-1, 0, 1, 2, 1, -1],
};

export function partes(nome) {
  const m = /^([A-G][#b]?)(.*)$/.exec(nome || '');
  if (!m) return null;
  const raiz = SUS.indexOf(BEM[m[1]] || m[1]);
  const tipo = m[2] in INTERVALOS ? m[2] : '';
  return { raiz, tipo };
}

function shapeViolao(nome) {
  const p = partes(nome);
  if (!p) return null;
  const chave = SUS[p.raiz] + p.tipo;
  const aberto = ABERTOS[chave] || ABERTOS[nome];
  if (aberto) return { casas: [...aberto].map((c) => (c === 'x' ? -1 : +c)), pestana: 0 };
  const rE = (p.raiz - 4 + 12) % 12, rA = (p.raiz - 9 + 12) % 12;
  const usaE = rE <= rA;
  const r = usaE ? rE : rA;
  const forma = (usaE ? FORMA_E : FORMA_A)[p.tipo];
  return { casas: forma.map((f) => (f < 0 ? -1 : f + r)), pestana: r };
}

export function svgViolao(nome, cor) {
  const s = shapeViolao(nome);
  if (!s) return '';
  const tocadas = s.casas.filter((c) => c > 0);
  const max = Math.max(...tocadas, 0);
  const base = max > 4 ? Math.min(...tocadas) : 1;
  const W = 116, H = 112, x0 = 18, y0 = 20, dx = 17, dy = 18;
  let o = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Violão: ${nome}">`;
  if (base === 1) o += `<rect x="${x0 - 1}" y="${y0 - 4}" width="${dx * 5 + 2}" height="4" rx="1" fill="var(--papel)"/>`;
  else o += `<text x="${x0 - 7}" y="${y0 + dy * 0.68}" font-size="11" text-anchor="end" fill="var(--apagado)">${base}</text>`;
  for (let i = 0; i <= 5; i++) o += `<line x1="${x0}" x2="${x0 + dx * 5}" y1="${y0 + i * dy * 0.9 + (i ? 0 : 0)}" y2="${y0 + i * dy * 0.9}" stroke="var(--linha-forte)" stroke-width="1"/>`;
  for (let c = 0; c < 6; c++) o += `<line x1="${x0 + c * dx}" x2="${x0 + c * dx}" y1="${y0}" y2="${y0 + 5 * dy * 0.9}" stroke="var(--linha-forte)" stroke-width="${1.6 - c * 0.15}"/>`;
  if (s.pestana >= base && s.pestana > 0) {
    const cordas = s.casas.map((c, i) => (c === s.pestana ? i : null)).filter((i) => i !== null);
    if (cordas.length >= 2) {
      const y = y0 + (s.pestana - base + 0.5) * dy * 0.9;
      o += `<rect x="${x0 + cordas[0] * dx - 6}" y="${y - 6}" width="${(cordas.at(-1) - cordas[0]) * dx + 12}" height="12" rx="6" fill="${cor}"/>`;
    }
  }
  s.casas.forEach((c, i) => {
    const x = x0 + i * dx;
    if (c < 0) o += `<text x="${x}" y="${y0 - 8}" font-size="10" text-anchor="middle" fill="var(--apagado)">×</text>`;
    else if (c === 0) o += `<circle cx="${x}" cy="${y0 - 11}" r="3.6" fill="none" stroke="var(--apagado)" stroke-width="1.3"/>`;
    else if (c !== s.pestana || s.pestana === 0) o += `<circle cx="${x}" cy="${y0 + (c - base + 0.5) * dy * 0.9}" r="6" fill="${cor}"/>`;
  });
  return o + '</svg>';
}

export function svgPiano(nome, cor) {
  const p = partes(nome);
  if (!p) return '';
  const notas = new Set(INTERVALOS[p.tipo].map((i) => p.raiz + i));
  const brancas = [0, 2, 4, 5, 7, 9, 11], pretas = [1, 3, 6, 8, 10];
  const W = 140, H = 70, wk = W / 14;
  let o = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Piano: ${nome}">`;
  for (let oit = 0; oit < 2; oit++) brancas.forEach((n, i) => {
    const abs = n + oit * 12, on = notas.has(abs);
    o += `<rect x="${(oit * 7 + i) * wk + 0.5}" y="0" width="${wk - 1}" height="${H}" rx="2" fill="${on ? cor : 'var(--papel)'}"/>`;
  });
  const posPreta = { 1: 1, 3: 2, 6: 4, 8: 5, 10: 6 };
  for (let oit = 0; oit < 2; oit++) pretas.forEach((n) => {
    const abs = n + oit * 12, on = notas.has(abs);
    o += `<rect x="${(oit * 7 + posPreta[n]) * wk - wk * 0.32}" y="0" width="${wk * 0.64}" height="${H * 0.6}" rx="1.5" fill="${on ? cor : 'var(--mesa)'}"/>`;
  });
  return o + '</svg>';
}
