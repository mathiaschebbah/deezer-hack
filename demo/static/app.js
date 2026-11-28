{
// Léa utilise l'appli : elle découvre le profil de Sami, le like avec un commentaire, puis écrit et lance le mix.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const HEART = '<svg viewBox="0 0 24 24"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>';
let D, view = 'decouvrir', liked = null, sent = [], mix = [], playing = null, why = '';
const me = () => D.a.features.prenom, them = () => D.b.features.prenom;

function decouvrir() {
  const f = D.b.features, cards = D.texte.cards_b;
  const vit = D.b.labels.filter(l => l.confiance === 'haute').slice(0, 4);
  let h = `<div class="name">${esc(f.prenom)}</div>
    <p class="sub">${esc(f.top_artistes.slice(0, 3).join(' · '))} <span class="dz">♫ Deezer</span></p>
    <div class="photo p1"><button class="heart" data-like="photo" aria-label="Liker la photo">${HEART}</button></div>`;
  cards.forEach((c, i) => {
    h += `<div class="prompt"><div class="q">${esc(c.titre)}</div><div class="a">${esc(c.texte)}</div>
      <button class="heart${liked && liked.i === i ? ' on' : ''}" data-like="${i}" aria-label="Liker">${HEART}</button></div>`;
    if (i === 0 && vit.length) h += `<div class="vitals">${vit.map(l => `<div><b>${esc(SIT[l.situation] || l.situation)}</b>${esc(l.etiquette)}</div>`).join('')}</div>`;
    if (i === 1) h += '<div class="photo p2"></div>';
  });
  $('view').innerHTML = h + '<button class="skip" aria-label="Passer"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg></button>';
  $('view').querySelectorAll('[data-like]').forEach(b => b.onclick = () => openLike(b.dataset.like));
}
const SIT = {matin: 'le matin', trajet: 'en transport', voiture: 'en voiture', travail: 'au taf', sport: 'au sport', soir: 'le soir',
  dormir: 'pour dormir', fete: 'en soirée', fidelite: 'découvertes', intensite: 'le son', epoque: 'époque', humeur: 'humeur', fan: 'artistes', temps: 'écoute'};

function openLike(key) {
  const c = key === 'photo' ? null : D.texte.cards_b[+key];
  const ice = D.texte.icebreakers.map(q => q.question);
  $('sheet').innerHTML = `<div class="who">${esc(them())}</div><div class="panel">
    ${c ? `<div class="prompt"><div class="q">${esc(c.titre)}</div><div class="a">${esc(c.texte)}</div></div>` : '<div class="photo p1" style="height:220px;margin:0 0 6px"></div>'}
    <div class="chips" aria-label="Idées de commentaire">${ice.slice(0, 2).map(q => `<button type="button">${esc(q)}</button>`).join('')}</div>
    <input id="comment" placeholder="Ajouter un commentaire" aria-label="Commentaire">
    <button class="primary" id="send">Matcher avec ${esc(them())}</button>
    <button class="cancel" id="cancel">Annuler</button></div>`;
  $('sheet').hidden = false;
  $('sheet').querySelectorAll('.chips button').forEach(b => b.onclick = () => { $('comment').value = b.textContent; });
  $('cancel').onclick = () => { $('sheet').hidden = true; };
  $('send').onclick = () => {
    liked = {i: c ? +key : -1, card: c, comment: $('comment').value.trim()};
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
  const ice = D.texte.icebreakers.map(q => q.question);
  $('view').innerHTML = `<div class="chathead"><div class="av"></div><b>${esc(them())}</b></div>
    <div class="msgs">${liked ? `<div class="sys">vous avez matché</div>${liked.card ? `<div class="msg ref">${esc(liked.card.texte)}</div>` : ''}` :
      `<div class="sys">like un élément du profil de ${esc(them())} pour lancer la discussion</div>`}
      ${sent.map(m => `<div class="msg me">${esc(m)}</div>`).join('')}</div>
    <div class="sugg-title">idées tirées de vos écoutes</div>
    <div class="sugg">${ice.map((q, i) => `<button data-q="${i}">${esc(q)}</button>`).join('')}</div>
    <form class="compose" id="compose"><input id="txt" placeholder="Écris un message" aria-label="Message"><button>Envoyer</button></form>
    <div class="cta">${D.texte.cta.map(c => `<button data-cta="${esc(c.type)}">${esc(c.texte)}</button>`).join('')}</div>`;
  $('view').querySelectorAll('[data-q]').forEach(b => b.onclick = () => { $('txt').value = ice[+b.dataset.q]; $('txt').focus(); });
  $('compose').onsubmit = e => { e.preventDefault(); const t = $('txt').value.trim(); if (t) { sent.push(t); chat(); } };
  $('view').querySelectorAll('[data-cta]').forEach(b => b.onclick = () => {
    const t = b.dataset.cta, alb = D.commun.meme_artiste_album_different[0];
    if (t === 'mix') return show('mix');
    if (t === 'concert' && D.commun.concerts[0]) window.open(D.commun.concerts[0].sources.defaultUrl, '_blank', 'noopener');
    if (t === 'album' && alb) window.open('https://www.deezer.com/search/' + encodeURIComponent(alb.artiste + ' ' + alb.b), '_blank', 'noopener');
  });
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
  $('view').classList.remove('dark');
  document.querySelector('meta[name=theme-color]').content = v === 'mix' ? '#121216' : '#fefcfb';
  document.querySelectorAll('.tabbar button').forEach(b => b.dataset.v === v ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  if (v === 'chat') $('badge-chat').hidden = true;
  ({decouvrir, likes, chat, mix: mixView})[v]();
  $('view').scrollTop = 0;
}
document.querySelectorAll('.tabbar button').forEach(b => b.onclick = () => show(b.dataset.v));

fetch('/api/demo').then(r => r.ok ? r.json() : Promise.reject(r.status)).then(d => { D = d; initMix(); badges(); show(view); })
  .catch(() => { $('view').innerHTML = '<p class="empty">Le serveur ne répond pas.</p>'; });
}
