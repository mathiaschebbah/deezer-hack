'use strict';
const $ = id => document.getElementById(id);
let csrf = '';
function render({configured, slots}) {
  for (const k of ['a', 'b']) {
    const s = slots[k];
    $(`slot-${k}-status`).textContent = `${k.toUpperCase()} : ${s.connected ? 'connecté' + (s.name ? ' · ' + s.name : '') : 'pas connecté'}`;
    $(`slot-${k}-login`).disabled = !configured;
    $(`slot-${k}-logout`).disabled = !s.connected;
  }
  if (!configured) $('message').textContent = 'Renseigne DEEZER_CLIENT_ID dans .env, puis redémarre.';
}
async function load() {
  const data = await fetch('/api/session').then(r => r.json());
  csrf = data.csrf;
  for (const input of document.querySelectorAll('.csrf')) input.value = csrf;
  render(data);
}
for (const k of ['a', 'b']) $(`slot-${k}-logout`).onclick = async () => {
  const r = await fetch(`/api/slot/${k}/logout`, {method: 'POST', headers: {'X-CSRF-Token': csrf}});
  if (!r.ok) { $('message').textContent = 'La déconnexion a échoué.'; return; }
  await load();
};
load().catch(() => { $('message').textContent = 'Serveur injoignable.'; });
