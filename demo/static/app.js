{
// Léa utilise l'appli : elle découvre le profil de Selim, le like avec un commentaire, puis écrit et lance le mix.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const HEART = '<svg viewBox="0 0 24 24"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>';
let D, view = 'decouvrir', liked = null, sent = [], mix = [], playing = null, why = '';
const me = () => D.a.features.prenom, them = () => D.b.features.prenom;

// Profil dans la mise en page des applis de rencontre : en-tête, photos, prompts, sondage, prompt audio, infos.
const I = {
  back: '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>',
  undo: '<svg viewBox="0 0 24 24"><path d="M9 7H5V3M5 7a8 8 0 1 1-1 7"/></svg>',
  more: '<svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/></svg>',
  badge: '<svg class="badge-v" viewBox="0 0 24 24"><path d="M12 2l2.4 2.1 3.2-.3.9 3.1 2.8 1.6-1.1 3 1.1 3-2.8 1.6-.9 3.1-3.2-.3L12 22l-2.4-2.1-3.2.3-.9-3.1-2.8-1.6 1.1-3-1.1-3 2.8-1.6.9-3.1 3.2.3z"/><path d="M8.5 12.2l2.3 2.3 4.7-4.8" class="tick"/></svg>',
  age: '<svg viewBox="0 0 24 24"><path d="M6 20h12M8 20v-7h8v7M12 13V9M10 6.5a2 2 0 1 0 4 0C14 5 12 3 12 3s-2 2-2 3.5z"/></svg>',
  note: '<svg viewBox="0 0 24 24"><path d="M9 18V6l10-2v12"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="16" r="2"/></svg>',
  pin: '<svg viewBox="0 0 24 24"><path d="M12 21s-6-5.5-6-11a6 6 0 0 1 12 0c0 5.5-6 11-6 11z"/><circle cx="12" cy="10" r="2"/></svg>',
  sun: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6L19 19M5 19l1.4-1.4M17.6 6.4L19 5"/></svg>',
  car: '<svg viewBox="0 0 24 24"><path d="M4 16V12l2-5h12l2 5v4M4 16h16M7 16v2M17 16v2"/><circle cx="7.5" cy="13" r="1"/><circle cx="16.5" cy="13" r="1"/></svg>',
  search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z" fill="currentColor"/></svg>',
  pause: '<svg viewBox="0 0 24 24"><path d="M7 5h3v14H7zM14 5h3v14h-3z" fill="currentColor"/></svg>',
};
let likeables = {};
function heart(key) { return `<button class="heart${liked && liked.key === key ? ' on' : ''}" data-like="${esc(key)}" aria-label="Liker">${HEART}</button>`; }
function wave(seed) {  // forme d'onde décorative, stable pour un titre donné
  let x = +String(seed).slice(-6) || 7, bars = '';
  for (let i = 0; i < 44; i++) { x = (x * 9301 + 49297) % 233280; const h = 4 + (x / 233280) * 26 * Math.abs(Math.sin(i / 5)); bars += `<rect x="${i * 5}" y="${18 - h / 2}" width="2.4" height="${h}" rx="1.2"/>`; }
  return `<svg class="wave" viewBox="0 0 220 36" preserveAspectRatio="none">${bars}</svg>`;
}

function decouvrir() {
  const f = D.b.features, cards = D.texte.cards_b, L = Object.fromEntries(D.b.labels.map(l => [l.situation, l.etiquette]));
  const song = D.mix.find(t => t.de === 'b' && t.lufs !== undefined && f.top_artistes.includes(t.artiste)) || D.mix.find(t => t.de === 'b');
  const alb = D.commun.meme_artiste_album_different[0];
  likeables = {photo1: {photo: 'p1'}, photo2: {photo: 'p2', cap: 'son album de chevet'}, photo3: {photo: 'p3'}};
  cards.forEach((c, i) => likeables['c' + i] = {titre: c.titre, texte: c.texte});
  const poll = D.texte.cta.map((c, i) => ({key: 'poll' + i, texte: c.texte}));
  poll.forEach(p => likeables[p.key] = {titre: 'choisis notre premier date', texte: p.texte});
  likeables.voice = {titre: 'je ne m\'arrête pas de parler de', texte: song ? `${song.titre}, ${song.artiste}` : ''};
  // Data Cards habillées Deezer : ce sont elles qui portent l'insight tiré des écoutes
  const card = i => cards[i] ? `<div class="prompt dzc"><div class="dzh"><span class="dzword" role="img" aria-label="Deezer"></span><span class="dzs">d'après ses écoutes</span></div>
    <div class="q">${esc(cards[i].titre)}</div><div class="a">${esc(cards[i].texte)}</div>
    ${cards[i].base?.length ? `<div class="dzproof">trouvé dans : ${esc(cards[i].base.join(' · '))}</div>` : ''}${heart('c' + i)}</div>` : '';
  const rows = [[I.sun, L.matin], [I.car, L.voiture], [I.search, L.fidelite], [I.pin, 'Paris']].filter(r => r[1]);
  $('view').innerHTML = `
    <header class="topbar"><button aria-label="Retour" class="ic">${I.back}</button>
      <div class="tname">${esc(f.prenom)} ${I.badge}</div>
      <div class="tright"><button class="ic regen" id="regen" aria-label="Régénérer les textes">${I.undo}</button><button class="ic" aria-label="Plus">${I.more}</button></div></header>
    <div class="phead"><div class="name">${esc(f.prenom)} ${I.badge}</div><div class="meta">il/lui · <span class="act">actif aujourd'hui</span> · <span class="dz"><span class="dzword" role="img" aria-label="Deezer"></span></span></div></div>
    <div class="photo p1">${heart('photo1')}</div>
    ${card(0)}
    <div class="photo p2"><div class="cap">${esc(alb ? `team ${alb.b}, sans débat` : 'son album de chevet')}</div>${heart('photo2')}</div>
    <div class="poll"><div class="q">choisis notre premier date</div>
      ${poll.map(p => `<div class="opt"><span>${esc(p.texte)}</span>${heart(p.key)}</div>`).join('')}</div>
    ${song ? `<div class="prompt voice"><div class="q">je ne m'arrête pas de parler de</div>
      <div class="player"><button class="vplay" data-song="${esc(song.id)}" aria-label="Écouter ${esc(song.titre)}">${playing === song.id ? I.pause : I.play}</button>${wave(song.id)}</div>
      <div class="vt">${esc(song.titre)} · ${esc(song.artiste)}</div>${heart('voice')}</div>` : ''}
    ${card(1)}
    <div class="vit"><div class="vrow">${f.age ? `<span>${I.age}${esc(f.age)}</span>` : ''}<span>${I.note}${esc(f.top_artistes[0])}</span><span>${I.note}${esc(Object.keys(f.genres)[0] || '')}</span></div>
      ${rows.map(([ic, t]) => `<div class="vline">${ic}<span>${esc(t)}</span></div>`).join('')}</div>
    ${card(2)}
    <div class="photo p3">${heart('photo3')}</div>
    ${card(3)}
    <button class="skip" aria-label="Passer"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg></button>`;
  $('view').querySelectorAll('[data-like]').forEach(b => b.onclick = () => openLike(b.dataset.like));
  $('regen').onclick = () => load(true);
  const top = $('view').querySelector('.topbar');  // le nom n'apparaît dans la barre qu'une fois le grand titre passé
  $('view').onscroll = () => top.classList.toggle('scrolled', $('view').scrollTop > 70);
  $('view').querySelectorAll('[data-song]').forEach(b => b.onclick = () => {
    const p = $('player'), id = b.dataset.song;
    if (playing === id) { p.pause(); playing = null; } else { p.src = '/api/preview/' + id; p.play().catch(() => {}); playing = id; }
    b.innerHTML = playing === id ? I.pause : I.play;
  });
}
const SIT = {matin: 'le matin', trajet: 'en transport', voiture: 'en voiture', travail: 'au taf', sport: 'au sport', soir: 'le soir',
  dormir: 'pour dormir', fete: 'en soirée', fidelite: 'découvertes', intensite: 'le son', epoque: 'époque', humeur: 'humeur', fan: 'artistes', temps: 'écoute'};

// la meilleure question : album différent, puis ouverture de style, puis premier contraste de situation
function bestIce() {
  const qs = D.texte.icebreakers, rank = q => q.situation === 'album' ? 0 : q.situation === 'ouverture' ? 1 : 2;
  return qs.slice().sort((x, y) => rank(x) - rank(y))[0]?.question || '';
}
const CTA_LABEL = {mix: 'écouter ensemble', concert: 'sortir ensemble', album: 'à écouter', abonnement: 'sur Deezer'};
const dzCard = (label, text, attrs) => `<button type="button" class="dzice" ${attrs}><span class="dzh"><span class="dzword" role="img" aria-label="Deezer"></span><span class="dzs">${esc(label)}</span></span><span class="iq">${esc(text)}</span></button>`;
const dzIce = q => dzCard('pour lancer la conversation', q, 'data-ice');

function openLike(key) {
  const c = likeables[key] || {};
  const best = bestIce();
  $('sheet').innerHTML = `<div class="who">${esc(them())}</div><div class="panel">
    ${c.photo ? `<div class="photo ${esc(c.photo)}" style="height:240px;margin:0 0 6px"></div>` : `<div class="prompt"><div class="q">${esc(c.titre)}</div><div class="a">${esc(c.texte)}</div></div>`}
    ${best ? dzIce(best) : ''}
    <input id="comment" placeholder="Ajouter un commentaire" aria-label="Commentaire">
    <button class="primary" id="send">Matcher avec ${esc(them())}</button>
    <button class="cancel" id="cancel">Annuler</button></div>`;
  $('sheet').hidden = false;
  $('sheet').querySelectorAll('[data-ice]').forEach(b => b.onclick = () => { $('comment').value = best; });
  $('cancel').onclick = () => { $('sheet').hidden = true; };
  $('send').onclick = () => {
    liked = {key, card: c.texte ? c : null, comment: $('comment').value.trim()};
    if (liked.comment) sent.push(liked.comment);
    $('sheet').hidden = true; badges(); show('chat');
  };
}

function likes() {
  const alb = D.commun.meme_artiste_album_different[0];
  $('view').innerHTML = `<div class="h1">Tes likes <span class="pill">⚡ Boost</span></div><span class="select">Récents ▾</span>
    <button class="likecard" id="lk"><span class="bubble">${esc(alb ? `team ${alb.b} ou team ${alb.a} ?` : 'on écoute pareil')}</span>
      <div class="who">${esc(them())}</div><div class="photo p1 mini"></div></button>
    <div class="grid2"><div class="likecard"><span class="small">a liké ta playlist</span><div class="who" style="font-size:18px">${esc(them())}</div></div>
    <div class="likecard"><span class="small">même pont sonore</span><div class="who" style="font-size:18px">${esc(D.commun.pont_sonore?.b.playlist || '')}</div></div></div>`;
  $('lk').onclick = () => show('decouvrir');
}

function chat() {
  const best = bestIce();
  const msgs = [];
  if (liked && liked.card) msgs.push(`<div class="liked-ref"><span>a liké</span>${esc(liked.card.texte)}</div>`);
  sent.forEach(m => msgs.push(`<div class="bub me">${esc(m)}</div>`));
  $('view').classList.add('chatview');
  $('view').innerHTML = `
    <header class="topbar"><button class="ic" data-go="likes" aria-label="Retour">${I.back}</button>
      <div class="tname">${esc(them())} ${I.badge}</div><div class="tright"><button class="ic" aria-label="Plus">${I.more}</button></div></header>
    <nav class="ctabs"><button aria-current="page">Chat</button><button data-go="decouvrir">Profil</button></nav>
    <div class="thread">${msgs.length ? msgs.join('') : `<p class="hint">like un élément du profil de ${esc(them())} pour commencer</p>`}</div>
    <div class="dock">
      <p class="hint">double tape pour liker un message</p>
      <div class="ideas">${best && !sent.includes(best) ? dzIce(best) : ''}${D.texte.cta.map(c => dzCard(CTA_LABEL[c.type] || 'sur Deezer', c.texte, `data-cta="${esc(c.type)}"`)).join('')}</div>
      <form class="send" id="compose"><input id="txt" placeholder="Envoyer un message" aria-label="Message"><button class="mic" aria-label="Envoyer"><svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg></button></form>
    </div>`;
  $('view').querySelectorAll('[data-go]').forEach(b => b.onclick = () => show(b.dataset.go));
  $('view').querySelectorAll('[data-ice]').forEach(b => b.onclick = () => { $('txt').value = best; $('txt').focus(); });
  $('compose').onsubmit = e => { e.preventDefault(); const t = $('txt').value.trim(); if (t) { sent.push(t); chat(); } };
  $('view').querySelectorAll('.bub').forEach(b => b.ondblclick = () => b.classList.toggle('loved'));
  $('view').querySelectorAll('[data-cta]').forEach(b => b.onclick = () => {
    const t = b.dataset.cta, alb = D.commun.meme_artiste_album_different[0];
    if (t === 'mix') return show('mix');
    if (t === 'concert' && D.commun.concerts[0]) window.open(D.commun.concerts[0].sources.defaultUrl, '_blank', 'noopener');
    if (t === 'album' && alb) window.open('https://www.deezer.com/search/' + encodeURIComponent(alb.artiste + ' ' + alb.b), '_blank', 'noopener');
  });
  const th = $('view').querySelector('.thread'); th.scrollTop = th.scrollHeight;
}

function initMix() {
  const ok = D.mix.filter(t => t.lufs !== undefined && t.playlist !== 'asmr dodo');
  const a = ok.filter(t => t.de === 'a'), b = ok.filter(t => t.de === 'b'), pont = D.commun.pont_sonore;
  mix = []; for (let i = 0; i < Math.max(a.length, b.length); i++) { if (a[i]) mix.push(a[i]); if (b[i]) mix.push(b[i]); }
  if (pont) mix.sort((x, y) => [pont.a.playlist, pont.b.playlist].includes(y.playlist) - [pont.a.playlist, pont.b.playlist].includes(x.playlist));
  why = 'ça commence par vos deux playlists qui sonnent pareil, puis ça alterne vos univers.';
}
const REACT = {
  calme: m => (m.sort((x, y) => x.lufs - y.lufs), 'on baisse d\'un cran : les titres les plus doux de vos deux biblis.'),
  energie: m => (m.sort((x, y) => y.lufs - x.lufs), 'on remonte le son.'),
  a: m => (m.sort((x, y) => (y.de === 'a') - (x.de === 'a')), `plus de ${me()}.`),
  b: m => (m.sort((x, y) => (y.de === 'b') - (x.de === 'b')), `plus de ${them()}.`),
  ban: m => `« ${m.shift().titre} » retiré, il reviendra pas.`,
};
function mixView() {
  $('view').classList.add('dark');
  $('view').innerHTML = `<div class="mut">mix à deux · extraits Deezer</div><div class="mixh">${esc(me())} × ${esc(them())}</div>
    <div class="why">${esc(why)}</div>
    <div class="react"><button data-r="calme">plus calme</button><button data-r="energie">plus d'énergie</button><button data-r="a">plus de ${esc(me())}</button><button data-r="b">plus de ${esc(them())}</button><button data-r="ban">pas celui-là</button></div>
    ${mix.slice(0, 15).map((t, i) => `<div class="trk${playing === t.id ? ' on' : ''}"><button class="play" data-p="${i}" aria-label="Écouter ${esc(t.titre)}">${playing === t.id ? '❚❚' : '▶'}</button>
      <div><div class="t">${esc(t.titre)}</div><div class="mut">${esc(t.artiste)}</div></div><span class="tag ${esc(t.de)}">${esc(t.de === 'a' ? me() : them())}</span></div>`).join('')}`;
  $('view').querySelectorAll('[data-r]').forEach(b => b.onclick = () => { why = REACT[b.dataset.r](mix); mixView(); });
  $('view').querySelectorAll('[data-p]').forEach(b => b.onclick = () => {
    const t = mix[+b.dataset.p], p = $('player');
    if (playing === t.id) { p.pause(); playing = null; } else { p.src = '/api/preview/' + t.id; p.play().catch(() => {}); playing = t.id; }
    mixView();
  });
}

function badges() {
  $('badge-likes').hidden = false; $('badge-likes').textContent = '1';
  $('badge-chat').hidden = !liked; $('badge-chat').textContent = '1';
}
function show(v) {
  view = v;
  $('view').onscroll = null;
  $('view').classList.remove('dark', 'chatview');
  document.querySelector('meta[name=theme-color]').content = v === 'mix' ? '#121216' : '#fefcfb';
  document.querySelectorAll('.tabbar button').forEach(b => b.dataset.v === v ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  if (v === 'chat') $('badge-chat').hidden = true;
  ({decouvrir, likes, chat, mix: mixView})[v]();
  $('view').scrollTop = 0;
}
document.querySelectorAll('.tabbar button').forEach(b => b.onclick = () => show(b.dataset.v));

// pour la démo : le bouton de l'en-tête relance toute la chaîne (qualification et rédaction LLM) et repart de zéro
async function load(refresh) {
  const btn = document.getElementById('regen');
  if (btn) { btn.classList.add('spin'); btn.disabled = true; }
  try {
    const r = await fetch('/api/demo' + (refresh ? '?refresh=1' : ''));
    if (!r.ok) throw r.status;
    D = await r.json();
    liked = null; sent = []; playing = null; $('player').pause(); initMix(); badges(); show(view);
  } catch (e) {
    if (btn) { btn.classList.remove('spin'); btn.disabled = false; }
    if (!D) $('view').innerHTML = '<p class="empty">Le serveur ne répond pas.</p>';
  }
}
load(false);
}
