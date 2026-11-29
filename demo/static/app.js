{
// L'utilisatrice (D.a) est sur Hinge : elle découvre le profil de D.b, like un élément avec un commentaire, matche, écrit, puis lance le mix à deux.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
// msgs : la conversation avec D.b ({de: 'a'|'b', texte, heure}) ; used : textes d'icebreakers déjà posés dans la saisie
let D, view = 'explorer', liked = null, msgs = [], used = new Set(), iceOpen = false, duoClosed = false, mix = [], playing = null, why = '', likeables = {}, ptab = 'mon';
const me = () => D.a.features.prenom, them = () => D.b.features.prenom;
const smooth = () => matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';

// icônes au trait, grille 24 (dessins maison, pas ceux de Hinge)
const svg = (d, cls = '') => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
const ROSETTE = 'M14.38 3.11A2.6 2.6 0 0 1 18.51 5.49A2.6 2.6 0 0 1 20.89 9.62A2.6 2.6 0 0 1 20.89 14.38A2.6 2.6 0 0 1 18.51 18.51A2.6 2.6 0 0 1 14.38 20.89A2.6 2.6 0 0 1 9.62 20.89A2.6 2.6 0 0 1 5.49 18.51A2.6 2.6 0 0 1 3.11 14.38A2.6 2.6 0 0 1 3.11 9.62A2.6 2.6 0 0 1 5.49 5.49A2.6 2.6 0 0 1 9.62 3.11A2.6 2.6 0 0 1 14.38 3.11z';  // rosette à 12 festons
const I = {
  back: '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>',
  more: '<svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/></svg>',
  badge: `<svg class="badge-v" viewBox="0 0 24 24" aria-label="vérifié" role="img"><path d="${ROSETTE}"/><path d="M8.5 12.2l2.3 2.3 4.7-4.8" class="tick"/></svg>`,
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z" fill="currentColor"/></svg>',
  pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h3v14H7zM14 5h3v14h-3z" fill="currentColor"/></svg>',
  sliders: svg('M3 5.5h9M18 5.5h3M3 12h2.5M11.5 12H21M3 18.5h10M19 18.5h2M15 3a2.5 2.5 0 1 1 0 5a2.5 2.5 0 1 1 0-5zM8.5 9.5a2.5 2.5 0 1 1 0 5a2.5 2.5 0 1 1 0-5zM16 16a2.5 2.5 0 1 1 0 5a2.5 2.5 0 1 1 0-5z'),
  chev: svg('M6 9l6 6 6-6'),
  undo: svg('M9 14L4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11'),
  dots: svg('M5 12h.01M12 12h.01M19 12h.01'),
  heart: svg('M12 20.2s-7.4-4.6-7.4-10.3A4.2 4.2 0 0 1 12 7.2a4.2 4.2 0 0 1 7.4 2.7c0 5.7-7.4 10.3-7.4 10.3z'),
  rewind: svg('M20 12a8 8 0 1 1-2.5-5.8M20 4.5v4h-4M12 8v4.5l3 1.8'),
  x: svg('M6 6l12 12M18 6L6 18', 'x'),
  info: svg('M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18zM12 11v5.5M12 7.6h.01', 'info'),
  rose: svg('M6.5 6.5c0 4 2.4 6.5 5.5 6.5s5.5-2.5 5.5-6.5M6.5 6.5c1.6-.2 3-1 3.8-2.6.6.8 1.1 1.1 1.7 1.1s1.1-.3 1.7-1.1c.8 1.6 2.2 2.4 3.8 2.6M12 5c-1.6.4-2.4 2-1.6 3.1s2.9.8 3-.7M12 13v8M12 17.5c-.4-1.9-2-3.1-4.2-3.1.2 2 1.9 3.3 4.2 3.1z'),
  sparkle: svg('M12 3q1 8 9 9q-8 1-9 9q-1-8-9-9q8-1 9-9z'),
  pen: svg('M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4'),
  gear: svg('M10.1 5L10.5 2.5L13.5 2.5L13.9 5L15.6 5.8L17.6 4.2L19.8 6.4L18.2 8.4L19 10.1L21.5 10.5L21.5 13.5L19 13.9L18.2 15.6L19.8 17.6L17.6 19.8L15.6 18.2L13.9 19L13.5 21.5L10.5 21.5L10.1 19L8.4 18.2L6.4 19.8L4.2 17.6L5.8 15.6L5 13.9L2.5 13.5L2.5 10.5L5 10.1L5.8 8.4L4.2 6.4L6.4 4.2L8.4 5.8zM12 9a3 3 0 1 1 0 6a3 3 0 1 1 0-6z'),
  note: svg('M9 18V6l10-2v12M9 18a2 2 0 1 1-4 0a2 2 0 1 1 4 0zM19 16a2 2 0 1 1-4 0a2 2 0 1 1 4 0z'),
  regen: svg('M20 12a8 8 0 1 1-2.3-5.7M20 4v4.5h-4.5'),
  phone: svg('M5 4h3l2 5-2.5 1.5a11 11 0 0 0 6 6L15 14l5 2v3a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z'),
  video: svg('M3 7a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM16 10l5-3v10l-5-3'),
  mic: svg('M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21'),
  up: svg('M12 19V5M6 11l6-6 6 6'),
  chevl: svg('M15 5l-7 7 7 7'),
  selfie: svg(ROSETTE + 'M12 9.2a2.8 2.8 0 1 1 0 5.6a2.8 2.8 0 1 1 0-5.6z'),
  filtre: svg('M3 12s3.3-6 9-6c1.6 0 3 .5 4.2 1.1M21 12s-3.3 6-9 6c-1.6 0-3-.5-4.2-1.1M4 20L20 4M9.6 14.4a3.4 3.4 0 0 1 4.8-4.8'),
  main: svg('M8 13V6.5a1.5 1.5 0 0 1 3 0V12M11 11V4.5a1.5 1.5 0 0 1 3 0V12M14 11.5V6a1.5 1.5 0 0 1 3 0v8c0 4-2.5 7-6 7c-2.8 0-4.3-1.5-5.7-3.8L3.8 14.4a1.5 1.5 0 0 1 2.6-1.5L8 15'),
  liste: svg('M9 7h11M9 12h11M9 17h11M4.5 7h.01M4.5 12h.01M4.5 17h.01'),
  tick: svg('M7 12.5l3.2 3.2L17 9'),
  aide: svg('M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18zM9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .9-1 1.6v.3M12 17h.01'),
  cadenas: svg('M6.5 11h11v9.5h-11zM8.5 11V8a3.5 3.5 0 0 1 7 0v3'),
  infini: svg('M12 12c-2-2.8-3.7-4-5.5-4a4 4 0 0 0 0 8c1.8 0 3.5-1.2 5.5-4zm0 0c2 2.8 3.7 4 5.5 4a4 4 0 0 0 0-8c-1.8 0-3.5 1.2-5.5 4z'),
  clock: svg('M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18zM12 7.5V12l3 2'),
  pulse: svg('M3 12h4l2.5-6 5 12 2.5-6h4'),
  cal: svg('M4 6.5h16V20H4zM4 10.5h16M8.5 4v4M15.5 4v4'),
  casque: svg('M4 15v-3a8 8 0 0 1 16 0v3M4 15h3.5v5H4zM16.5 15H20v5h-3.5z'),
  boost: svg('M13.5 3L6 13.5h5.5L10 21l8-11h-5.5z'),
};
const TABS_TOP = 128.8, BAR_H = 116;  // onglets du profil collés sous la barre compacte (IMG_6039 : soulignement à 160,67 pt), barre d'Explorer haute de 116 pt (IMG_6032)
const HEART = '<svg viewBox="0 0 24 24"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>';
const HMARK = '<span class="hmark" aria-hidden="true"><img src="/brand/hinge-h.svg" alt=""></span>';

// une image absente (photo pas encore déposée, fichier de marque manquant) est retirée : le repli posé dessous apparaît
document.addEventListener('error', e => { if (e.target.tagName === 'IMG') e.target.remove(); }, true);
const ph = (who, n, alt = '') => `<div class="ph g${n}" data-i="${esc([...String(D[who].features.prenom || '?')][0].toUpperCase())}"><img src="/photos/${who}-${n}.jpg" alt="${esc(alt)}"></div>`;
const like = key => `<button class="like${liked?.key === key ? ' on' : ''}" data-like="${esc(key)}" aria-label="Liker">${I.heart}</button>`;
const heart = key => `<button class="heart${liked?.key === key ? ' on' : ''}" data-like="${esc(key)}" aria-label="Liker">${HEART}</button>`;

function explorer() {
  const f = D.b.features, cards = D.texte.cards_b || [], L = Object.fromEntries((D.b.labels || []).map(l => [l.situation, l.etiquette]));
  const song = D.mix.find(t => t.de === 'b' && (f.top_artistes || []).includes(t.artiste)) || D.mix.find(t => t.de === 'b');
  likeables = {p1: {photo: 1}, p2: {photo: 2}};  // Kiddy a deux photos
  cards.forEach((c, i) => likeables['c' + i] = {titre: c.titre, texte: c.texte, reaction: c.reaction});
  // cartes de réponse façon Hinge, remplies avec ses vraies données d'écoute (absentes : la carte saute)
  const answers = [['Mon album de chevet', f.albums_favoris?.[0]],
    ['Je ne m\'arrête pas de parler de', song && `${song.titre}, ${song.artiste}`, song],
    ['Le matin, en musique', L.matin || f.top_artistes?.[1]]]
    .filter(a => a[1]).map(([titre, texte, s], i) => {
      likeables['r' + i] = {titre, texte};
      return `<div class="ans"><p class="q">${esc(titre)}</p><p class="a">${esc(texte)}${s ? '' : ' <i class="sp"></i>'}</p>
        ${s ? `<button class="listen" data-song="${esc(s.id)}">${playing === s.id ? I.pause : I.play}<span>Écouter l'extrait</span></button>` : ''}${like('r' + i)}</div>`;
    });
  const dzc = i => cards[i] ? `<div class="prompt dzc"><div class="dzh"><span class="dzword" role="img" aria-label="Deezer"></span><span class="dzs">d'après mes écoutes</span></div>
    <div class="q">${esc(cards[i].titre)}</div><div class="a">${esc(cards[i].texte)}</div>${heart('c' + i)}</div>` : '';
  const photo = (n, cap) => `<div class="pcard${cap ? ' cap' : ''}">${cap ? `<p class="pq">${cap}</p>` : ''}<div class="pimg">${ph('b', n, `Photo de ${f.prenom}`)}${like('p' + n)}</div></div>`;
  // carte d'infos façon Hinge (IMG_6028, 6032), remplie avec ses vraies habitudes d'écoute plutôt qu'avec un état civil inventé
  const hb = f.habitudes || {}, per = Object.entries(f.periodes || {}).sort((x, y) => y[1] - x[1])[0]?.[0];
  const genre = Object.entries(f.genres || {}).sort((x, y) => y[1].part_pct - x[1].part_pct)[0]?.[0];
  const vit = [[I.note, genre], [I.clock, {morning_pct: 'Le matin', afternoon_pct: 'L\'après-midi', evening_pct: 'Le soir'}[per]],
    [I.pulse, f.son?.tempo_median_bpm && `${f.son.tempo_median_bpm} BPM`], [I.cal, hb.mois_couverts && `${hb.mois_couverts} mois d'écoute`]].filter(v => v[1]);
  const rows = [[I.casque, f.top_artistes?.[0] && `Top artiste : ${f.top_artistes[0]}`], [I.heart, hb.fandom_artiste && `Fan de ${hb.fandom_artiste}`],
    [I.liste, hb.playlists && `${hb.playlists} playlists`]].filter(v => v[1]);
  const vitals = `<div class="vit"><div class="vrow">${vit.map(([ic, t]) => `<span>${ic}${esc(t)}</span>`).join('')}</div>${rows.map(([ic, t]) => `<p>${ic}${esc(t)}</p>`).join('')}</div>`;
  const banner = id => `<div class="banner"><button class="bpill"${id ? ` id="${id}"` : ''} data-dz>Relie Deezer</button><p>Relie ton compte Deezer pour voir ce que vos écoutes racontent de vous deux.</p></div>`;
  $('view').innerHTML = `
    <div class="filters">${I.sliders}<span class="chip">Signals</span><span class="chip on">Âge ${I.chev}</span><span class="chip">Taille ${I.chev}</span><span class="chip">Type de relation recherché ${I.chev}</span><span class="chip">Actif·ve aujourd'hui</span><span class="chip">Nouveau membre</span><span class="chip more2">Afficher plus</span></div>
    ${banner('link-dz')}
    <header class="phead"><h1>${esc(f.prenom)}</h1><span class="new">Nouveau membre</span><span class="undo">${I.undo}</span>
      <details class="more"><summary aria-label="Plus d'options">${I.dots}</summary>
        <div class="menu"><button id="regen" class="regen">${I.regen}Régénérer les textes</button></div></details></header><i class="sent" aria-hidden="true"></i>
    <p class="pron">${f.pronoms ? `${esc(f.pronoms)} · ` : ''}Actif aujourd'hui</p>
    ${photo(1)}${answers[0] || ''}${vitals}${dzc(0)}${photo(2, 'Bande-son de cette photo')}${answers[1] || ''}${dzc(1)}${answers[2] || ''}${dzc(2)}${dzc(3)}${dzc(4)}
    <div class="float"><button class="fb" id="rewind" aria-label="Revenir">${I.rewind}</button><button class="fb" aria-label="Passer">${I.x}</button></div>`;
  $('view').insertAdjacentHTML('afterbegin', `<div class="topbar xbar"><div><h2>${esc(f.prenom)}</h2><span class="xdots">${I.dots}</span>${banner()}</div></div>`);
  $('regen').onclick = () => load(true);
  $('view').querySelectorAll('[data-dz]').forEach(b => b.onclick = () => $('view').querySelector('.dzc')?.scrollIntoView({behavior: smooth(), block: 'start'}));
  $('rewind').onclick = () => $('view').scrollTo({top: 0, behavior: smooth()});
  $('view').querySelectorAll('[data-song]').forEach(b => b.onclick = () => {
    const p = $('player'), id = b.dataset.song;
    if (playing === id) { p.pause(); playing = null; } else { p.src = '/api/preview/' + id; p.play().catch(() => {}); playing = id; }
    b.firstElementChild.outerHTML = playing === id ? I.pause : I.play;
  });
}

function standouts() {
  const f = D.b.features, c = (D.texte.cards_b || []).slice().sort((x, y) => x.texte.length - y.texte.length)[0];
  likeables = {st: {titre: 'Et si je te disais que', texte: c?.texte}};
  $('view').innerHTML = `<header class="thead"><h1>Standouts</h1>${I.info}<span class="roses">${I.rose}Roses (0)</span></header>
    <div class="caro" id="caro"><div class="scard ghost"></div>
      <article class="scard" id="st">${ph('b', 1, `Photo de ${f.prenom}`)}<h2>${esc(f.prenom)}${I.badge}</h2>
        ${c ? `<div class="spanel"><p class="q">Et si je te disais que</p><p class="a">${esc(c.texte)}</p>
          <button class="rose" data-like="st" aria-label="Envoyer une rose">${I.rose}</button></div>` : ''}</article>
      <div class="scard ghost"></div><div class="scard ghost"></div></div>`;
  const sc = $('caro'), st = $('st');  // on ouvre centré sur la carte de D.b, ses voisines neutres dépassent de chaque côté
  sc.scrollLeft = st.offsetLeft - (sc.clientWidth - st.offsetWidth) / 2;
}

const empty = (illu, text) => `<div class="void"><img class="illu" src="/illu-${illu}.svg" alt=""><p class="vt">${text}</p>
  <button class="bt dark" data-go="profil">Modifie le profil</button><button class="bt line">${I.sparkle}Passer à HingeX</button></div>`;

function telike() {
  const c = liked?.card;
  $('view').innerHTML = `<header class="thead"><h1>Te like</h1></header>` + (liked
    ? `<button class="lcard" data-go="chat"><span class="lbub">${esc(liked.comment || (c ? `Tu as liké « ${c.texte} »` : 'Tu as liké sa photo'))}</span>
        <span class="lname">${esc(them())}</span>${ph('b', liked.photo || 1, `Photo de ${them()}`)}</button>`
    : empty('telike', 'Complète ton profil pour commencer à recevoir des Likes'));
}

// Kiddy est déjà un match au lancement de la démo : la ligne existe d'emblée, le parcours like → match reste possible
function matches() {
  $('view').innerHTML = `<header class="thead"><h1>Matches</h1></header>
    <button class="conv" data-go="chat">${ph('b', 1)}<span><b>${esc(them())}</b><small>${esc(msgs.at(-1)?.texte || 'À toi de jouer')}</small></span></button>`;
}

function profil() {
  // fr-FR ne groupe qu'à partir de 5 chiffres (minimumGroupingDigits = 2) : on force l'espace fine dès 1 000
  const f = D.a.features, h = f.habitudes || {}, nb = n => Number(n).toLocaleString('fr-FR').replace(/^(\d)(\d{3})(?!\d)/, '$1\u202f$2');
  // chiffres réels de son compte, ceux que le serveur fournit
  const stats = [[h.playlists, 'playlists'], [h.mois_couverts, 'mois'], [h.titres_favoris, 'favoris'],
    [h.artistes_decouverts_mois, 'artistes/mois']].filter(s => s[0] != null).slice(0, 3);
  $('view').innerHTML = `<header class="prhead"><span class="hlogo" role="img" aria-label="Hinge"><img src="/brand/hinge-logo.svg" alt=""></span><span class="prics">${I.sliders}${I.gear}</span></header>
    <div class="avr"><svg class="ring" viewBox="0 0 112 112" aria-hidden="true"><circle cx="56" cy="56" r="54"/><circle class="arc" cx="56" cy="56" r="54" pathLength="100" stroke-dasharray="57 100" transform="rotate(90 56 56)"/></svg>
      ${ph('a', 1, `Photo de ${f.prenom}`)}<span class="pen">${I.pen}</span><span class="pct">57&#8239;%</span></div>
    <h1 class="prname">${esc(f.prenom)}${I.badge}</h1><p class="prsub">Profil incomplet</p><i class="sent" aria-hidden="true"></i>
    <nav class="prtabs">${[['plus', 'Obtenir plus'], ['secu', 'Sécurité'], ['mon', 'Mon Hinge<i></i>']].map(([k, l]) =>
      `<button data-ptab="${k}"${ptab === k ? ' class="on" aria-current="page"' : ''}>${l}</button>`).join('')}</nav><div class="ptc">` + (ptab === 'mon' ? `
    <div class="pc hero"><span class="cic">${HMARK}<i class="bang" aria-hidden="true">!</i></span><h3>Complète ton profil</h3>
      <p>Tu y es presque : encore quelques détails à ajouter pour commencer à matcher.</p><button class="bo">Modifie le profil</button></div>
    <div class="pc row"><span class="cic">${I.note}</span><div><h3 class="dzt"><span class="dzword" role="img" aria-label="Deezer"></span> relié</h3>
      <p>${stats.length ? stats.map(([n, l]) => `${esc(nb(n))} ${l}`).join(' · ') : 'Tes écoutes nourrissent tes Data Cards.'}</p></div></div>
    <div class="pc row"><span class="cic">?</span><div><h3>Centre d'aide</h3><p>Sûreté, sécurité et plus encore</p></div></div>` : ptab === 'secu' ? secu() : plus()) + '</div>';
  $('view').insertAdjacentHTML('afterbegin', `<div class="topbar" aria-hidden="true"><div><h2>${esc(f.prenom)}${I.badge}</h2></div></div>`);
  $('view').querySelectorAll('[data-ptab]').forEach(b => b.onclick = () => {
    const top = $('view').scrollTop, stuck = $('view').classList.contains('stuck');
    ptab = b.dataset.ptab; profil();
    const v = $('view'), y = v.querySelector('.sent').getBoundingClientRect().top - v.getBoundingClientRect().top + v.scrollTop - TABS_TOP;
    v.scrollTop = stuck ? Math.max(top, y) : top;  // si les onglets étaient collés en haut, ils y restent
  });
}

// Profil, onglet Sécurité (IMG_6038 à 6041) : textes d'interface de Hinge, illustration maison
const SECU = [['selfie', 'Vérification du selfie', 'Ton selfie n\'a pas encore été vérifié.'],
  ['filtre', 'Filtre de commentaires', 'Masque les likes qui contiennent des termes irrespectueux.'],
  ['main', 'Liste Rouge', 'Bloque les personnes que tu connais.'],
  ['liste', 'Matchs passés', 'Évaluer ou signaler un match passé.']];
const RESS = [['cadenas', 'Sécurité personnelle', [['Comment signaler quelqu\'un sur Hinge', 'Découvre comment faire un signalement lorsque quelque chose ne va pas'],
    ['Protège-toi des escrocs', 'Les pièges à éviter en matière d\'escroqueries']]],
  ['infini', 'Communauté et inclusion', [['Notre guide du consentement', 'Comment aborder la question du consentement, en ligne comme en vrai'],
    ['Soutenir la diversité des genres', 'Découvre notre vision de la diversité des genres sur Hinge.']]],
  ['cadenas', 'Compte et confidentialité', [['Demander une copie de tes données', 'Comment télécharger une copie de tes données personnelles'],
    ['Comment supprimer ton compte Hinge', 'Découvre comment supprimer ou suspendre ton compte']]]];
function secu() {
  return `<div class="sec">${SECU.map(([ic, t, s]) => `<div class="pc sl"><span class="cic${ic === 'filtre' ? ' on' : ''}">${I[ic]}${ic === 'filtre' ? `<i class="ok">${I.tick}</i>` : ''}</span><div><h3>${t}</h3><p>${s}</p></div></div>`).join('')}</div>
    <h2 class="sech">Parcours nos ressources sur la sécurité</h2>
    <div class="duo2"><div class="rc">${I.phone}<span>Assistance téléphonique d'urgence</span></div><div class="rc">${I.aide}<span>Centre d'aide</span></div></div>
    <div class="guide"><img src="/illu-securite.svg" alt=""><h3>Conseils pour des rencontres en toute sécurité</h3><p>Notre guide pour rester en sécurité sans perdre ton enthousiasme</p></div>
    ${RESS.map(([ic, t, cards]) => `<h4 class="rsh">${I[ic]}${t}</h4><div class="rsc">${cards.map(([h, p]) => `<div class="rs"><h3>${h}</h3><p>${p}</p></div>`).join('')}</div>`).join('')}`;
}

// Profil, onglet Obtenir plus (IMG_6042 à 6044) : fonds en dégradé à la place des photos de Hinge
function plus() {
  const subs = [['X', 'Fais-toi remarquer plus vite et obtiens 3 fois plus de dates'], ['+', 'Envoie et vois autant de Likes que tu veux'], ['One', 'Concentre-toi sur les profils qui t\'intéressent']];
  return `<div class="subs">${subs.map(([k, t], i) => `<div class="sub s${i}"><p class="slogo" aria-label="Hinge${k}"><span class="hw"></span><span class="sx${k === '+' ? ' plus' : ''}">${k}</span></p>
      <p class="st">${t}</p><button class="sbt">Passer à la version supérieure</button></div>`).join('')}</div>
    <div class="pc sl bst"><span class="cic boost">${I.boost}<i class="n">0</i></span><div><h3>Boost</h3><p>Rends ton profil 11 fois plus visible.</p></div></div>
    <div class="pc sl bst"><span class="cic roses2">${I.rose}<i class="n">0</i></span><div><h3>Roses</h3><p>2 fois plus de chances d'obtenir un date</p></div></div>`;
}

// la meilleure question : album différent, puis ouverture de style, puis premier contraste de situation
function bestIce() {
  const qs = D.texte.icebreakers || [], rank = q => q.situation === 'album' ? 0 : q.situation === 'ouverture' ? 1 : 2;
  return qs.slice().sort((x, y) => rank(x) - rank(y))[0]?.question || '';
}
const dzIce = q => `<button type="button" class="dzice" data-ice><span class="dzh"><span class="dzword" role="img" aria-label="Deezer"></span><span class="dzs">pour lancer la conversation</span></span><span class="iq">${esc(q)}</span></button>`;

function openLike(key) {
  const c = likeables[key] || {}, best = c.reaction || bestIce();
  $('sheet').innerHTML = `<div class="who">${esc(them())}</div><div class="panel">
    ${c.photo ? ph('b', c.photo) : `<div class="prompt"><div class="q">${esc(c.titre)}</div><div class="a">${esc(c.texte)}</div></div>`}
    ${best ? dzIce(best) : ''}
    <input id="comment" placeholder="Ajouter un commentaire" aria-label="Commentaire">
    <button class="primary" id="send">Matcher avec ${esc(them())}</button>
    <button class="cancel" id="cancel">Annuler</button></div>`;
  $('sheet').hidden = false;
  $('sheet').querySelectorAll('[data-ice]').forEach(b => b.onclick = () => { $('comment').value = best; });
  $('cancel').onclick = () => { $('sheet').hidden = true; };
  $('send').onclick = () => {
    liked = {key, photo: c.photo, card: c.texte ? c : null, comment: $('comment').value.trim()};
    if (liked.comment) say(liked.comment);
    $('sheet').hidden = true; show('matches');
  };
}

const hhmm = () => new Date().toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'});
const say = texte => msgs.push({de: 'a', texte, heure: hhmm()});

// Rangée d'icebreakers Deezer au-dessus de la saisie : accroches (D.texte.icebreakers), invitation dans le Flow, puis CTA
function ideas() {
  const ctas = D.texte.cta || D.exploration?.cta || [], show1 = D.commun.concerts?.[0];
  const card = (kind, label, texte, action = '') => used.has(texte) ? '' :
    `<div class="dzice ice ${kind}" role="button" tabindex="0" data-txt="${esc(texte)}"><span class="dzh"><span class="dzword" role="img" aria-label="Deezer"></span><span class="dzs">d'après vos écoutes</span><span class="kind">${label}</span></span><span class="iq">${esc(texte)}</span>${action}</div>`;
  const ACT = {mix: ['Mix', '<button class="act" data-mix>Lancer le mix</button>'],
    concert: ['Concert', `<a class="act" href="#" data-fake title="Lien affilié Deezer factice pour la démo">Réserver</a>`],
    album: ['Album', '<button class="act" data-album>Écouter</button>'], abonnement: ['Deezer', '']};
  return [...(D.texte.icebreakers || []).map(q => card('hook', 'Accroche', q.question)),
    card('flow', 'Invite dans ton Flow', 'Je t\'invite dans mon Flow, dis-moi ce que t\'en penses', '<span class="flowdot">Flow</span>'),
    ...ctas.map(c => card('cta', (ACT[c.type] || ['Deezer'])[0], c.texte, (ACT[c.type] || [])[1] || ''))].join('');
}

function chat() {
  const thread = msgs.map((m, i) => {
    const next = msgs[i + 1], last = !next || next.de !== m.de, time = next && m.heure !== msgs[i - 1]?.heure;  // heure à chaque nouvelle minute, « Envoyé » sous le dernier
    return `${m.de === 'b' && last ? `<div class="mrow them">${ph('b', 1)}` : `<div class="mrow ${m.de === 'a' ? 'me' : 'them'}">`}<div class="bub ${m.de === 'a' ? 'me' : 'them'}${last ? ' end' : ''}">${esc(m.texte)}</div></div>
      ${m.de === 'a' && time ? `<p class="mtime">${esc(m.heure)}</p>` : ''}`;
  }).join('') + (msgs.at(-1)?.de === 'a' ? '<p class="mtime">Envoyé</p>' : '');
  const open = !msgs.length || iceOpen;
  $('view').innerHTML = `
    <header class="chead"><button class="back" data-go="matches" aria-label="Retour aux matches">${I.chevl}</button><h1>${esc(them())}</h1>
      <span class="cics">${I.phone}${I.video}${I.dots}</span></header>
    <nav class="ctabs2"><button aria-current="page">Chat</button><i aria-hidden="true"></i><button data-go="explorer">Profil</button></nav>
    <div class="thread2">${liked?.card ? `<div class="liked-ref"><span>a liké</span>${esc(liked.card.texte)}</div>` : ''}${msgs.length ? thread
      : `<div class="matched">${ph('b', 1, `Photo de ${them()}`)}<p>Vous avez matché avec ${esc(them())}</p><small>Lance la conversation avec un icebreaker Deezer</small></div>`}</div>
    ${msgs.length >= 4 && !duoClosed ? `<div class="duo"><span class="dzword" role="img" aria-label="Deezer"></span><p>Passez à Deezer Duo : un abonnement pour vous deux</p><button id="duo-x" aria-label="Fermer">${I.x}</button></div>` : ''}
    <div class="ices"${open ? '' : ' hidden'}>${ideas()}</div>
    <form class="compose2" id="compose">${msgs.length ? `<button type="button" class="icebtn" id="icebtn" aria-expanded="${open}">Icebreakers</button>` : ''}
      <input id="txt" placeholder="Envoie un message" aria-label="Message" autocomplete="off"><button class="sendb" id="sendb" aria-label="Micro">${I.mic}</button></form>`;
  const txt = $('txt'), btn = $('sendb');
  const sync = () => { const on = !!txt.value.trim(); btn.classList.toggle('on', on); btn.innerHTML = on ? I.up : I.mic; btn.setAttribute('aria-label', on ? 'Envoyer' : 'Micro'); };
  txt.oninput = sync;
  $('compose').onsubmit = e => { e.preventDefault(); const t = txt.value.trim(); if (t) { say(t); iceOpen = false; chat(); } };
  $('view').querySelectorAll('.ice').forEach(c => c.onclick = e => {
    if (e.target.closest('[data-mix]')) return show('mix');
    if (e.target.closest('[data-fake]')) return e.preventDefault();  // lien affilié factice
    if (e.target.closest('[data-album]')) { const alb = D.commun.meme_artiste_album_different?.[0]; return alb && window.open('https://www.deezer.com/search/' + encodeURIComponent(alb.artiste + ' ' + alb.b), '_blank', 'noopener'); }
    used.add(c.dataset.txt); txt.value = c.dataset.txt; c.remove(); sync(); txt.focus();  // l'utilisatrice garde la main : rien n'est envoyé
  });
  if ($('icebtn')) $('icebtn').onclick = () => { iceOpen = !iceOpen; chat(); $('txt').focus(); };
  if ($('duo-x')) $('duo-x').onclick = () => { duoClosed = true; chat(); };
  $('view').querySelectorAll('.bub').forEach(b => b.ondblclick = () => b.classList.toggle('loved'));
  const th = $('view').querySelector('.thread2'); th.scrollTop = th.scrollHeight;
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
  $('view').innerHTML = `<button class="ic mback" data-go="chat" aria-label="Retour">${I.back}</button>
    <div class="mut">mix à deux · extraits Deezer</div><div class="mixh">${esc(me())} × ${esc(them())}</div>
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

const TAB = {chat: 'matches', mix: 'matches'};  // écrans poussés : l'onglet parent reste allumé
function show(v) {
  view = v;
  document.querySelector('.app').dataset.v = v;
  $('view').className = 'view ' + v;
  document.querySelector('meta[name=theme-color]').content = v === 'mix' ? '#121216' : '#fffefd';
  document.querySelectorAll('.tabbar button').forEach(b => b.dataset.v === (TAB[v] || v) ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  ({explorer, standouts, telike, matches, profil, chat, mix: mixView})[v]();
  $('view').scrollTop = 0; $('view').classList.remove('stuck');
}
document.querySelectorAll('.tabbar button').forEach(b => b.onclick = () => show(b.dataset.v));
// barre compacte (nom centré) dès que les onglets du profil ou l'en-tête d'Explorer passent sous elle
$('view').addEventListener('scroll', () => {
  const s = $('view').querySelector('.sent');
  $('view').classList.toggle('stuck', !!s && s.getBoundingClientRect().top <= (view === 'profil' ? TABS_TOP : BAR_H));
}, {passive: true});
$('view').addEventListener('click', e => {
  const go = e.target.closest('[data-go]'), lk = e.target.closest('[data-like]');
  if (go) show(go.dataset.go); else if (lk) openLike(lk.dataset.like);
});

// pour la démo : « Régénérer les textes » (menu ⋯ d'Explorer) relance toute la chaîne côté serveur et repart de zéro
async function load(refresh) {
  const btn = $('regen');
  if (btn) { btn.classList.add('spin'); btn.disabled = true; }
  try {
    const r = await fetch('/api/demo' + (refresh ? '?refresh=1' : ''));
    if (!r.ok) throw r.status;
    D = await r.json();
    liked = null; msgs = []; used = new Set(); iceOpen = false; duoClosed = false; playing = null; $('player').pause(); initMix();
    $('tab-av').innerHTML = ph('a', 1);
    show(view);
  } catch (e) {
    if (btn) { btn.classList.remove('spin'); btn.disabled = false; }
    if (!D) $('view').innerHTML = '<p class="empty">Le serveur ne répond pas.</p>';
  }
}
load(false);
}
