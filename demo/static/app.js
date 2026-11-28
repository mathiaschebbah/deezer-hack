{
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
let D = null, view = 'profil-a', mix = [], sent = [], playing = null;

const label = (side, sit) => D[side].labels.find(l => l.situation === sit);
const name = side => D[side].features.prenom;

function labsHtml(side, sits) {
  const labs = D[side].labels.filter(l => !sits || sits.includes(l.situation));
  return labs.map(l => `<div class="lab"><span class="e">${esc(l.situation)} : ${esc(l.etiquette)}</span><span class="conf ${esc(l.confiance)}">${esc(l.confiance)}</span>
    <div class="p">preuves : ${l.preuves.map(p => esc(p) + ' = ' + esc(JSON.stringify(get(D[side].features, p)))).join(' · ')}</div></div>`).join('')
    + D[side].rejets.map(l => `<div class="lab rej"><span class="e">${esc(l.situation)} : ${esc(l.etiquette)}</span> <span class="conf basse">rejeté</span></div>`).join('');
}
const get = (o, path) => path.split('.').reduce((x, k) => x?.[k], o);

function profil(side) {
  const f = D[side].features, cards = D.texte['cards_' + side];
  const photos = [`<div class="photo ${side}">${esc(f.prenom)}</div>`, `<div class="photo ${side}" style="height:220px;filter:hue-rotate(40deg)"></div>`];
  let html = `<div class="pname">${esc(f.prenom)}</div><p class="pmeta">${esc(f.top_artistes.slice(0, 3).join(' · '))} <span class="deezer-chip">♫ Connecté à Deezer</span></p>` + photos[0];
  cards.forEach((c, i) => {
    html += `<div class="prompt"><div class="k">${esc(c.titre)}</div><div class="v">${esc(c.texte)}</div>
      <div class="src">d'après : ${esc(c.base.join(', '))}</div><button class="like" aria-pressed="false" aria-label="J'aime">♥</button></div>`;
    if (i === 1) html += photos[1];
  });
  $('screen').innerHTML = html;
  $('backstage').innerHTML = `<p class="muted small">Features de ${esc(f.prenom)} (code), puis étiquettes choisies par le LLM parmi l'index, chacune avec ses preuves. Les rejets n'avaient pas de preuve valide.</p>` + labsHtml(side);
}

function match() {
  const c = D.commun, pont = c.pont_sonore, alb = c.meme_artiste_album_different[0];
  const contrasts = D.a.labels.map(la => [la, label('b', la.situation)]).filter(([la, lb]) => lb && la.etiquette !== lb.etiquette).slice(0, 3);
  $('screen').innerHTML = `<div class="duo"><div class="av a">${esc(name('a')[0])}</div><div class="av b">${esc(name('b')[0])}</div></div>
    <div class="h">C'est un match</div>
    ${alb ? `<div class="tile"><b>Même artiste, album différent</b>${esc(alb.artiste)} : ${esc(name('a'))} préfère ${esc(alb.a)}, ${esc(name('b'))} ${esc(alb.b)}.</div>` : ''}
    ${pont ? `<div class="tile"><b>Ce qui vous rapproche dans le son</b>« ${esc(pont.a.playlist)} » et « ${esc(pont.b.playlist)} » sonnent pareil : même volume, même tempo.</div>` : ''}
    <div class="tile"><b>Ce que vous pouvez vous apprendre</b>${[['a', 'b'], ['b', 'a']].flatMap(([x, y]) => (c[x + '_peut_ouvrir_' + y] || []).slice(0, 1).map(o =>
      `<div>${esc(name(x))} peut faire découvrir le style ${esc(o.genre)} à ${esc(name(y))}, via ${esc(o.via[0])}.</div>`)).join('')}</div>
    <div class="tile"><b>Rien qu'à eux</b><div class="vs"><div>${esc(name('a'))} : ${esc(c.singularites_a.artistes_rien_qu_a_elle_ou_lui.join(', '))}</div><div>${esc(name('b'))} : ${esc(c.singularites_b.artistes_rien_qu_a_elle_ou_lui.join(', '))}</div></div></div>
    <div class="tile"><b>Ce que vous vivez différemment</b><div class="vs">${contrasts.map(([la, lb]) => `<div>${esc(name('a'))} : ${esc(la.etiquette)}</div><div>${esc(name('b'))} : ${esc(lb.etiquette)}</div>`).join('')}</div></div>
    ${c.artistes_en_commun.length ? `<div class="tile"><b>Artistes en commun</b>${esc(c.artistes_en_commun.join(', '))}</div>` : ''}`;
  $('backstage').innerHTML = `<p class="muted small">Calculé par le code, sans LLM : artistes communs, album favori par artiste, paire de playlists la plus proche en volume, basses et tempo.</p><pre>${esc(JSON.stringify(c, null, 1))}</pre>`;
}

function chat() {
  const ice = D.texte.icebreakers.filter(q => q.de === 'a');
  $('screen').innerHTML = `<div class="chathead"><div class="av b">${esc(name('b')[0])}</div><b>${esc(name('b'))}</b></div>
    <div class="msgs" id="msgs"><div class="sys">Vous avez matché. ${esc(name('a'))}, à toi d'écrire.</div>${sent.map(m => `<div class="msg me">${esc(m)}</div>`).join('')}</div>
    <div class="sugg"><b>Idées pour lancer la conversation, d'après vos écoutes</b>${ice.map((q, i) => `<button data-q="${i}">${esc(q.question)}</button>`).join('')}</div>
    <div class="ctas">${D.texte.cta.map(c => `<button class="cta" data-cta="${esc(c.type)}">${esc(c.texte)}</button>`).join('')}</div>`;
  $('screen').querySelectorAll('[data-q]').forEach(b => b.onclick = () => { sent.push(ice[+b.dataset.q].question); chat(); });
  $('screen').querySelectorAll('[data-cta]').forEach(b => b.onclick = () => {
    if (b.dataset.cta === 'mix') return show('mix');
    if (b.dataset.cta === 'concert' && D.commun.concerts[0]) window.open(D.commun.concerts[0].sources.defaultUrl, '_blank', 'noopener');
  });
  $('backstage').innerHTML = `<p class="muted small">Questions et CTA écrits par le LLM à partir des seules étiquettes vérifiées des deux profils.</p><pre>${esc(JSON.stringify(D.texte.icebreakers.concat(D.texte.cta), null, 1))}</pre>`;
}

// mix : on alterne les deux profils, en commençant par le pont sonore ; chaque réaction réordonne
function initMix() {
  const ok = D.mix.filter(t => t.lufs !== undefined && t.playlist !== 'asmr dodo');
  const a = ok.filter(t => t.de === 'a'), b = ok.filter(t => t.de === 'b');
  mix = []; for (let i = 0; i < Math.max(a.length, b.length); i++) { if (a[i]) mix.push(a[i]); if (b[i]) mix.push(b[i]); }
  const pont = D.commun.pont_sonore;
  if (pont) mix.sort((x, y) => (y.playlist === pont.a.playlist || y.playlist === pont.b.playlist) - (x.playlist === pont.a.playlist || x.playlist === pont.b.playlist));
}
const REACT = {
  calme: ['Plus calme', m => m.sort((x, y) => x.lufs - y.lufs), 'Le mix passe aux titres les moins forts de vos deux bibliothèques.'],
  energie: ['Plus d\'énergie', m => m.sort((x, y) => (y.sub_pct - y.lufs * 3) - (x.sub_pct - x.lufs * 3)), 'Basses et volume en tête.'],
  a: [null, m => m.sort((x, y) => (y.de === 'a') - (x.de === 'a')), null],
  b: [null, m => m.sort((x, y) => (y.de === 'b') - (x.de === 'b')), null],
};
let why = 'Le mix commence par vos deux playlists qui sonnent pareil, puis alterne vos univers.';
function mixView() {
  $('screen').innerHTML = `<div class="dark"><div class="muted small">Mix à deux</div><h3>${esc(name('a'))} × ${esc(name('b'))}</h3><p class="muted small">${mix.length} titres · extraits 30 s Deezer</p>
    <div class="why">${esc(why)}</div>
    <div class="react"><button data-r="calme">Plus calme</button><button data-r="energie">Plus d'énergie</button><button data-r="a">Plus de ${esc(name('a'))}</button><button data-r="b">Plus de ${esc(name('b'))}</button><button data-r="ban">Pas celui-là</button></div>
    ${mix.slice(0, 12).map((t, i) => `<div class="trk${playing === t.id ? ' on' : ''}"><button class="play" data-p="${i}" aria-label="Écouter ${esc(t.titre)}">${playing === t.id ? '❚❚' : '▶'}</button>
      <div><div class="t">${esc(t.titre)}</div><div class="s">${esc(t.artiste)} · ${esc(t.lufs)} LUFS · sub ${esc(t.sub_pct)} %</div></div><span class="tag ${esc(t.de)}">${esc(name(t.de))}</span></div>`).join('')}</div>`;
  $('screen').querySelectorAll('[data-r]').forEach(b => b.onclick = () => {
    const r = b.dataset.r;
    if (r === 'ban') { why = `« ${mix[0].titre} » retiré : il ne reviendra pas.`; mix.shift(); }
    else { REACT[r][1](mix); why = REACT[r][2] || `Le mix penche vers les titres de ${name(r)}.`; }
    mixView();
  });
  $('screen').querySelectorAll('[data-p]').forEach(b => b.onclick = () => {
    const t = mix[+b.dataset.p], p = $('player');
    if (playing === t.id) { p.pause(); playing = null; } else { p.src = '/api/preview/' + t.id; p.play().catch(() => {}); playing = t.id; }
    mixView();
  });
  $('backstage').innerHTML = `<p class="muted small">Chaque titre est un vrai titre Deezer, mesuré sur son extrait : volume (LUFS), part de basses, tempo. Les réactions réordonnent le mix à partir de ces mesures. Dans le produit, elles appelleraient artistMix, trackMix, le tuner et les clusters de mood.</p>`;
}

function show(v) {
  view = v;
  document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === v));
  ({'profil-a': () => profil('a'), 'profil-b': () => profil('b'), match, chat, mix: mixView})[v]();
  $('screen').scrollTop = 0;
}
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => show(b.dataset.v));
$('screen').addEventListener('click', e => { const l = e.target.closest('.like'); if (l) l.setAttribute('aria-pressed', l.getAttribute('aria-pressed') !== 'true'); });

async function load(refresh) {
  $('screen').innerHTML = '<p class="loading">' + (refresh ? 'Le LLM qualifie les deux profils…' : 'Chargement du duo…') + '</p>';
  const r = await fetch('/api/demo' + (refresh ? '?refresh=1' : ''));
  if (!r.ok) { $('screen').innerHTML = '<p class="loading">Erreur du backend. Voir le terminal.</p>'; return; }
  D = await r.json(); sent = []; initMix();
  const m = D.metriques, cost = [m.qualif_a, m.qualif_b, m.redaction].reduce((s, x) => s + (x.cout_usd || 0), 0);
  $('metrics').textContent = `${m.modele} · ${(m.qualif_a.secondes + m.qualif_b.secondes + m.redaction.secondes).toFixed(1)} s · ${cost.toFixed(4)} $ pour ce duo`;
  show(view);
}
$('refresh').onclick = () => load(true);
load(false);
}
