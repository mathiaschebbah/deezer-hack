"""Vérifie une carte écrite par le LLM : fidélité aux faits, voix, longueur, sujets et tournures."""
import hashlib
import re

from cards.facts import RAW_KIND
from prompts import DATA_CARDS

MARQUEURS = re.compile(r"\b(change mon avis|je dis ça je dis rien|je m'excuserai pas|red flag|green flag|la base|validé|askip|mid|banni de mes recos)\b", re.I)
EXEMPLES = [MARQUEURS.sub(' ', x.lower()) for x in re.findall(r"<exemple[^>]*>(.*?)</exemple\w*>", DATA_CARDS)]
ACTIVITES = re.compile(r"zumba|\brun\b|running|gym|sport|muscu|voiture|\bcar\b|dodo|sleep|douche|\btaf\b|study|révis", re.I)
OFF_LIMITS = re.compile(r"\b(carte bancaire|argent|fric|thune|salaire|riche|pauvre|grosse|moche|religion|dieu|origine|"
                        r"pays|race|malade|santé|poids|physique|régime|sexe|sexy|nu|nue|lit|âge(?! d'or)|gros(?! (classique|banger|son|tube|goût|morceau|fan|kif|débat)))\b", re.I)
BANNED_PHRASES = re.compile(r"\bbann|colline|je parie que tu|laisse-moi deviner|je devine|biblioth[eè]que|\b(frr|wsh|sah)\b", re.I)
SECTION_NEEDS = {'entendre': {'commun'}, 'embrouille': {'debat'}}


def check(c, facts, raw, names):
    """Renvoie les raisons de rejeter une carte, ou une liste vide si elle passe."""
    why = []
    used = [facts[i] for i in c['faits'] if i in facts]
    if len(used) < len(c['faits']):
        why.append('fait inconnu')
    if any(p['ref'] not in raw[p['personne']][RAW_KIND[p['kind']]] for p in c['preuves']):
        why.append('preuve absente des listes')
    if not used and not any(p['personne'] == 'b' for p in c['preuves']):
        why.append('ne parle pas de MOI')
    need = SECTION_NEEDS.get(c['section'])
    if need and not any(f['famille'] in need for f in used):
        why.append('section sans le bon type de fait')
    if any(n in c['card'].lower() for n in names) or re.search(r"\b(il|elle|lui|ils|elles)\b", c['card'].lower()):
        why.append('troisième personne')
    limit = 12 if c['section'] == 'reve' else 10
    if len(c['card'].split()) > limit or len(c['reaction'].split()) > 14 or len(c['ouverture'].split()) > 13:
        why.append('trop long')
    cited = ' '.join(f['fait'] for f in used)
    if any(n not in cited for t in (c['card'], c['reaction'], c['ouverture'])
           for n in re.findall(r"\d+", re.sub(r"\btop \d\b", '', t.lower()))):
        why.append('chiffre hors des faits')
    if OFF_LIMITS.search(' '.join((c['card'], c['reaction'], c['ouverture']))):
        why.append('sujet interdit')
    if BANNED_PHRASES.search(c['card']):
        why.append('tournure interdite')
    names = {p['ref'] for f in used for p in f['preuves']} | set(re.findall(r"« ([^»]+) »", ' '.join(f['fait'] for f in used)))
    bare = c['card']
    for n in sorted(names, key=len, reverse=True):
        bare = re.sub(re.escape(n), 'X', bare, flags=re.I)
    if bare.count(',') > 2:
        why.append('trop de virgules')
    grams = set()
    for t in (c['card'], c['ouverture']):
        words = re.findall(r"\w+", MARQUEURS.sub(' ', t.lower()))
        grams |= {' '.join(words[i:i + 5]) for i in range(len(words) - 4)}
    if any(g in ' '.join(re.findall(r"\w+", e)) for e in EXEMPLES for g in grams):
        why.append("recopie un exemple")
    if c['section'] != 'reve':
        ctx = {m.group(0).lower() for m in ACTIVITES.finditer(bare)}
        source = (cited + ' ' + ' '.join(p['ref'] for p in c['preuves'])).lower()
        if any(w not in source for w in ctx):
            why.append('contexte emprunté à un autre fait')
    for f in used:
        for p in f['preuves']:
            title = re.sub(r"\s*\([^)]*\)$", '', p['ref']).lower()
            if p['kind'] == 'banni' and 'banni' in c['card'].lower() and title not in c['card'].lower():
                why.append('généralise le fait')
    return why


def markers(c):
    return {m.group(0).lower() for m in MARQUEURS.finditer(c['card'])} - {'banni de mes recos'}


def opening(c):
    """Renvoie les deux premiers mots de la carte, sans les noms propres. Deux cartes qui commencent pareil se ressemblent trop."""
    return ' '.join(re.findall(r"[a-zà-ÿ']+", c['card'].lower())[:2])


def key(c):
    return hashlib.sha1('|'.join(sorted(c['faits']) + sorted(p['ref'] for p in c['preuves'])).encode()).hexdigest()[:12]
