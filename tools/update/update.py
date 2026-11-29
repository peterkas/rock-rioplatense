#!/usr/bin/env python3
"""Actualización semanal de Rock Rioplatense.

1. Descarga de la API oficial de Ticketmaster (Discovery API) los conciertos de música en
   España de los próximos 12 meses.
2. Clasifica a cada artista:
   - en tools/update/artists.json (vigilados)  -> sus conciertos se añaden solos
     (salvo los marcados "ambiguous", que van a revisión);
   - en "exclude"                              -> se ignoran;
   - desconocidos                              -> se consulta su país en Wikidata y, si no
     aparece, en MusicBrainz (APIs abiertas). Si es argentino o uruguayo, va a revisión;
     nunca se publica sin que una persona lo confirme. Los resultados se guardan en
     tools/update/cache.json para no repetir consultas.
3. Fusiona con data.js: añade conciertos nuevos, marca cancelados/aplazados, completa hora y
   precio que falten, quita los conciertos pasados y mueve el periodo cubierto a hoy + 12 meses.
4. Escribe un informe (--report) y, aparte, lo que necesita revisión humana (--review).

Solo usa la biblioteca estándar de Python. La clave de Ticketmaster se lee de la variable de
entorno TICKETMASTER_API_KEY (en GitHub, un secret) o, en un Mac, del llavero
(servicio "rock-rioplatense-ticketmaster").
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / 'data.js'
ARTISTS = HERE / 'artists.json'
CACHE = HERE / 'cache.json'

UA = 'RockRioplatense/1.0 ( https://github.com/peterkas/rock-rioplatense )'
TM_URL = 'https://app.ticketmaster.com/discovery/v2/events.json'
WD_URL = 'https://www.wikidata.org/w/api.php'
MB_URL = 'https://musicbrainz.org/ws/2/artist'
RIO = {'AR', 'UY'}
WD_COUNTRY = {'Q414': 'AR', 'Q77': 'UY'}
WD_MUSIC_TYPES = {'Q215380', 'Q5741069', 'Q2088357', 'Q9212979', 'Q56816954'}
WD_MUSIC_JOBS = {'Q177220', 'Q639669', 'Q2252262', 'Q488205', 'Q36834', 'Q855091', 'Q753110', 'Q130857', 'Q183945'}
MUSIC_RE = re.compile(r'cantante|cantautor|banda|grupo musical|grupo de |m[uú]sic|rapero|rapera|trapero|d[uú]o |orquesta|'
                      r'singer|band|musician|rapper|songwriter|\bdj\b', re.I)
PACKAGE_RE = re.compile(r'\b(vip|paquete|package|upgrade|experiencia|experience|meet ?& ?greet)\b', re.I)
SKIP_RE = re.compile(r'\b(parking|aparcamiento|merchandising|guardarropa|bus|autob[uú]s)\b', re.I)
TM_STATUS = {'cancelled': 'cancelado', 'postponed': 'aplazado'}
CACHE_DAYS = {'found': 365, 'none': 120}


# ── Utilidades ────────────────────────────────────────────────────────────────

def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    s = s.replace('&', ' y ')
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def slug(s, n=28):
    return norm(s).replace(' ', '-')[:n].strip('-')


def fmt_eur(x):
    s = f'{x:.2f}'.replace('.', ',')
    return (s[:-3] if s.endswith(',00') else s) + ' €'


def add_days(d, n):
    return (dt.date.fromisoformat(d) + dt.timedelta(days=n)).isoformat()


_last_call = {}


def http_json(url, params, min_interval=0.3, retries=4):
    """GET con User-Agent identificable, espaciado por host y reintentos ante 429/5xx."""
    host = urllib.parse.urlsplit(url).netloc
    full = url + '?' + urllib.parse.urlencode(params)
    for attempt in range(retries):
        wait = _last_call.get(host, 0) + min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call[host] = time.monotonic()
        req = urllib.request.Request(full, headers={'User-Agent': UA, 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 * 2 ** attempt)
                continue
            # Nunca se incluye la URL en el error: puede contener la clave de la API.
            raise RuntimeError(f'{host}: HTTP {e.code}') from None
        except urllib.error.URLError as e:
            if attempt < retries - 1:
                time.sleep(2 * 2 ** attempt)
                continue
            raise RuntimeError(f'{host}: {e.reason}') from None


# ── data.js ──────────────────────────────────────────────────────────────────

FIELD_ORDER = ['id', 'artist', 'country', 'genre', 'date', 'time', 'city', 'region', 'venue',
               'price', 'tour', 'note', 'status', 'url', 'source', 'refs']

HEADER = """// Datos de Rock Rioplatense: conciertos de artistas argentinos y uruguayos en España.
//
// FORMATO: la lista `concerts` está en JSON estricto (comillas dobles, sin comas al final)
// porque la mantiene la tarea semanal tools/update/update.py. Si la editas a mano, respeta
// ese formato y ejecuta ./tools/test.sh antes de subir.
//
// Un concierto = una fecha en una ciudad (una gira de 6 fechas son 6 entradas).
//   id        único y estable: minúsculas, números y guiones (enlaces e ics/<id>.ics)
//   artist    nombre del artista o grupo
//   country   "AR" | "UY" | "AR/MX"… (países de origen; el primero manda en el filtro)
//   genre     "rock" | "urbano" | "pop" | "folk" | "cumbia" | "tango" | "tributo"
//   date      AAAA-MM-DD          time  (opcional) "HH:MM"
//   city, venue                   region (opcional) provincia, si no es obvia
//   price     (opcional) texto: "desde 39,70 €"
//   url       ficha con información y enlaces de compra
//   tour      (opcional) gira o disco que presenta      note (opcional) aclaración breve
//   status    (opcional) "cancelado" | "aplazado"
//   source    dominios separados por " · "
//   refs      (opcional) identificadores en las fuentes ("tm:<id de Ticketmaster>"), para
//             reconocer el mismo concierto de una semana a otra. No tocar.

"""


def read_data(path=DATA):
    s = path.read_text(encoding='utf-8')
    m = re.search(r'const concerts = (\[.*?\n\]);', s, re.S)
    if not m:
        raise SystemExit('data.js: no encuentro "const concerts = [ … ];" en formato JSON')
    concerts = json.loads(m.group(1))
    consts = {k: re.search(rf"const {k}\s*=\s*'([^']*)'", s).group(1) for k in ('WINDOW_START', 'WINDOW_END', 'UPDATED')}
    consts['STALE_AFTER_DAYS'] = int(re.search(r'const STALE_AFTER_DAYS\s*=\s*(\d+)', s).group(1))
    return concerts, consts


def write_data(concerts, consts, path=DATA):
    concerts = sorted(concerts, key=lambda c: (c['date'], c.get('time') or '', c['artist'], c['id']))
    lines = []
    for c in concerts:
        o = {k: c[k] for k in FIELD_ORDER if k in c and c[k] not in (None, '', [])}
        o.update({k: v for k, v in c.items() if k not in o and v not in (None, '', [])})
        lines.append('  ' + json.dumps(o, ensure_ascii=False))
    body = (HEADER + 'const concerts = [\n' + ',\n'.join(lines) + '\n];\n\n'
            '// ── Periodo cubierto (lo actualiza la tarea semanal) ──\n'
            f"const WINDOW_START = '{consts['WINDOW_START']}';   // primer día del periodo cubierto\n"
            f"const WINDOW_END   = '{consts['WINDOW_END']}';   // último día (12 meses)\n"
            f"const UPDATED      = '{consts['UPDATED']}';   // fecha de la última revisión de fuentes\n"
            f"const STALE_AFTER_DAYS = {consts['STALE_AFTER_DAYS']};         // a partir de cuántos días se avisa de que los datos son antiguos\n")
    path.write_text(body, encoding='utf-8')


# ── Ticketmaster ─────────────────────────────────────────────────────────────

def tm_key():
    key = os.environ.get('TICKETMASTER_API_KEY', '').strip()
    if key:
        return key
    try:  # Mac: llavero
        out = subprocess.run(['security', 'find-generic-password', '-s', 'rock-rioplatense-ticketmaster', '-w'],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() if out.returncode == 0 else ''
    except Exception:
        return ''


def tm_fetch(key, start, end, log):
    """Todos los eventos de música en España entre start y end, en ventanas de 15 días
    (la API no deja pasar de 1.000 resultados por consulta)."""
    events, cur = [], dt.date.fromisoformat(start)
    stop = dt.date.fromisoformat(end) + dt.timedelta(days=1)
    while cur < stop:
        nxt = min(cur + dt.timedelta(days=15), stop)
        page = 0
        while True:
            d = http_json(TM_URL, {
                'apikey': key, 'countryCode': 'ES', 'classificationName': 'music', 'locale': '*',
                'size': 200, 'page': page, 'sort': 'date,asc',
                'startDateTime': f'{cur}T00:00:00Z', 'endDateTime': f'{nxt}T00:00:00Z'}, min_interval=0.25)
            events += (d.get('_embedded') or {}).get('events', [])
            total = (d.get('page') or {}).get('totalPages', 0)
            page += 1
            if page >= total:
                break
            if page * 200 >= 1000:
                log.append(f'Ticketmaster: más de 1.000 eventos entre {cur} y {nxt}; puede faltar alguno.')
                break
        cur = nxt
    return events


def tm_event(ev):
    emb = ev.get('_embedded') or {}
    venue = (emb.get('venues') or [{}])[0]
    start = (ev.get('dates') or {}).get('start') or {}
    prices = [p['min'] for p in ev.get('priceRanges') or [] if isinstance(p.get('min'), (int, float)) and p['min'] > 0]
    return {
        'ref': 'tm:' + ev['id'],
        'name': ev.get('name', ''),
        'performers': [a['name'] for a in emb.get('attractions') or [] if a.get('name')],
        'date': start.get('localDate'),
        'time': (start.get('localTime') or '')[:5] or None,
        'city': ((venue.get('city') or {}).get('name') or '').strip(),
        'venue': (venue.get('name') or '').strip(),
        'price': min(prices) if prices else None,
        'url': ev.get('url', ''),
        'status': ((ev.get('dates') or {}).get('status') or {}).get('code', ''),
    }


# ── Clasificación de artistas ────────────────────────────────────────────────

class Classifier:
    def __init__(self, artists, cache, today, lookups=True, log=None):
        self.watch, self.ambiguous, self.exclude = {}, {}, set()
        for a in artists['artists']:
            for n in [a['name'], *a.get('aliases', [])]:
                (self.ambiguous if a.get('ambiguous') else self.watch)[norm(n)] = a
        self.exclude = {norm(x['name']) for x in artists.get('exclude', [])}
        self.cache, self.today, self.lookups, self.log = cache, today, lookups, log if log is not None else []
        self.queries = 0

    def classify(self, name):
        """→ ('watch'|'ambiguous'|'detected'|'skip', info)"""
        k = norm(name)
        if not k:
            return 'skip', None
        if k in self.watch:
            return 'watch', self.watch[k]
        if k in self.ambiguous:
            return 'ambiguous', self.ambiguous[k]
        if k in self.exclude:
            return 'skip', None
        info = self.lookup(name)
        if info and set(info.get('countries', [])) & RIO:
            return 'detected', info
        return 'skip', None

    def lookup(self, name):
        k = norm(name)
        c = self.cache.get(k)
        if c:
            age = (dt.date.fromisoformat(self.today) - dt.date.fromisoformat(c['checked'])).days
            if c.get('via') == 'revisión manual' or age < CACHE_DAYS['found' if c.get('countries') else 'none']:
                return c
        if not self.lookups:
            return c
        try:
            info = wikidata(name) or musicbrainz(name) or {'countries': [], 'via': 'sin datos'}
            self.queries += 1
        except RuntimeError as e:
            self.log.append(f'Consulta de nacionalidad fallida para «{name}»: {e}')
            return c
        info.update({'name': name, 'checked': self.today})
        self.cache[k] = info
        return info


def wikidata(name):
    d = http_json(WD_URL, {'action': 'wbsearchentities', 'format': 'json', 'language': 'es', 'uselang': 'es',
                           'type': 'item', 'limit': 6, 'search': name}, min_interval=0.3)
    ids = [x['id'] for x in d.get('search', [])
           if norm(name) in (norm(x.get('label', '')), norm((x.get('match') or {}).get('text', '')))]
    if not ids:
        return None
    e = http_json(WD_URL, {'action': 'wbgetentities', 'format': 'json', 'ids': '|'.join(ids[:6]),
                           'props': 'claims|descriptions', 'languages': 'es|en'}, min_interval=0.3)
    found_any = False
    for qid in ids:
        ent = (e.get('entities') or {}).get(qid) or {}
        claims = ent.get('claims') or {}

        def vals(p):
            return {((c.get('mainsnak') or {}).get('datavalue') or {}).get('value', {}).get('id') for c in claims.get(p, [])} - {None}
        descs = ent.get('descriptions') or {}
        desc = (descs.get('es') or descs.get('en') or {}).get('value', '')
        musical = bool(vals('P31') & WD_MUSIC_TYPES or vals('P106') & WD_MUSIC_JOBS or MUSIC_RE.search(desc))
        if not musical:
            continue
        found_any = True
        countries = {WD_COUNTRY[v] for p in ('P27', 'P495') for v in vals(p) if v in WD_COUNTRY}
        if re.search(r'argentin', desc, re.I):
            countries.add('AR')
        if re.search(r'urugua', desc, re.I):
            countries.add('UY')
        if countries:
            return {'countries': sorted(countries), 'via': f'Wikidata {qid}', 'desc': desc}
    return {'countries': [], 'via': 'Wikidata'} if found_any else None


def musicbrainz(name):
    d = http_json(MB_URL, {'fmt': 'json', 'limit': 5, 'query': f'artist:"{name}"'}, min_interval=1.5)
    for a in d.get('artists', []):
        if a.get('score', 0) >= 95 and norm(a.get('name', '')) == norm(name):
            area = (a.get('area') or {}).get('name', '')
            c = a.get('country') or {'Argentina': 'AR', 'Uruguay': 'UY'}.get(area, '')
            desc = ' · '.join(x for x in (area, a.get('disambiguation', '')) if x)
            return {'countries': [c] if c in RIO else [], 'via': 'MusicBrainz', 'desc': desc}
    return None


# ── Fusión con data.js ───────────────────────────────────────────────────────

def match_performers(ev, clf):
    """Devuelve [(estado, info, nombre)] de los artistas del evento que interesan."""
    names = ev['performers'] or [re.split(r'\s+[-–:|]\s+', ev['name'])[0]]
    out = []
    for n in names:
        st, info = clf.classify(n)
        if st != 'skip':
            out.append((st, info, n))
    if not out and not ev['performers']:
        # Sin artistas asociados: buscar un artista vigilado dentro del título del evento.
        t = f' {norm(ev["name"])} '
        for k, a in clf.watch.items():
            if len(k) >= 5 and f' {k} ' in t:
                out.append(('watch', a, a['name']))
                break
    return out


def merge(concerts, events, clf, today):
    rep = {'added': [], 'updated': [], 'removed': [], 'missing': [], 'review': {}}
    by_key = {(norm(c['artist']), c['date']): c for c in concerts}
    by_ref = {r: c for c in concerts for r in c.get('refs', [])}
    ids = {c['id'] for c in concerts}
    groups = {}
    for ev in events:
        if not ev['date'] or ev['date'] < today or SKIP_RE.search(ev['name']):
            continue
        for st, info, pname in match_performers(ev, clf):
            if st == 'watch':
                groups.setdefault((norm(info['name']), ev['date']), (info, []))[1].append(ev)
            else:
                r = rep['review'].setdefault(norm(pname), {'name': pname, 'kind': st, 'info': info, 'events': {}})
                r['events'].setdefault((ev['date'], norm(ev['city'])), ev)
    seen = set()
    for key, (artist, evs) in sorted(groups.items(), key=lambda kv: kv[0][1]):
        # El evento "principal": entrada normal (no VIP) y más barata.
        evs.sort(key=lambda e: (bool(PACKAGE_RE.search(e['name'])), e['price'] if e['price'] else 1e9))
        ev = evs[0]
        refs = sorted({e['ref'] for e in evs})
        status = next((TM_STATUS[e['status']] for e in evs if e['status'] in TM_STATUS), None)
        c = next((by_ref[r] for r in refs if r in by_ref), None) or by_key.get(key)
        if c:
            seen.add(c['id'])
            changes = []
            if sorted(set(c.get('refs', [])) | set(refs)) != c.get('refs', []):
                c['refs'] = sorted(set(c.get('refs', [])) | set(refs))
            if not c.get('time') and ev['time']:
                c['time'] = ev['time']; changes.append(f'hora {ev["time"]}')
            if not c.get('price') and ev['price']:
                c['price'] = f'desde {fmt_eur(ev["price"])}'; changes.append(f'precio {c["price"]}')
            if status and c.get('status') != status:
                c['status'] = status; changes.append(status.upper())
            if 'ticketmaster.es' not in c.get('source', ''):
                c['source'] = (c.get('source', '') + ' · ticketmaster.es').strip(' ·')
            if changes:
                rep['updated'].append((c, changes))
            continue
        if status == 'cancelado':
            continue
        base = f'{slug(artist["name"], 20)}-{slug(ev["city"], 16) or "es"}-{ev["date"].replace("-", "")}'
        cid, n = base, 2
        while cid in ids:
            cid, n = f'{base}-{n}', n + 1
        new = {'id': cid, 'artist': artist['name'], 'country': artist['country'], 'genre': artist['genre'],
               'date': ev['date'], 'time': ev['time'], 'city': ev['city'], 'venue': ev['venue'],
               'price': f'desde {fmt_eur(ev["price"])}' if ev['price'] else None,
               'url': ev['url'], 'source': 'ticketmaster.es', 'refs': refs}
        if status:
            new['status'] = status
        if norm(artist['name']) not in norm(ev['name']) and not any(norm(a) in norm(ev['name']) for a in artist.get('aliases', [])):
            new['note'] = f'Dentro de «{ev["name"].strip()}».'
        concerts.append(new); ids.add(cid); by_key[key] = new; seen.add(cid)
        rep['added'].append(new)
    keep = []
    for c in concerts:
        if c['date'] < today:
            rep['removed'].append(c)
        else:
            keep.append(c)
            if any(r.startswith('tm:') for r in c.get('refs', [])) and c['id'] not in seen and not c.get('status'):
                rep['missing'].append(c)
    concerts[:] = keep
    return rep


# ── Informe ──────────────────────────────────────────────────────────────────

WD = ['lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom']
MO = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
FLAG = {'AR': '🇦🇷', 'UY': '🇺🇾', 'MX': '🇲🇽', 'ES': '🇪🇸'}


def fdate(d):
    x = dt.date.fromisoformat(d)
    return f'{WD[x.weekday()]} {x.day} {MO[x.month - 1]} {x.year}'


def line(c):
    return (f'- **{c["artist"]}** — {fdate(c["date"])}{" · " + c["time"] if c.get("time") else ""} · '
            f'{c["city"]} · {c["venue"]}' + (f' — [entradas]({c["url"]})' if c.get('url') else ''))


def build_report(rep, stats, log, today):
    out = [f'## Actualización automática — {fdate(today)}', '',
           f'Fuente: API oficial de Ticketmaster ({stats["tm"]} eventos de música en España revisados). '
           f'Nacionalidades: Wikidata y MusicBrainz ({stats["queries"]} consultas nuevas).', '']
    sec = [('➕ Añadidos', rep['added'], line),
           ('✏️ Cambios', rep['updated'], lambda u: line(u[0]) + f' — {", ".join(u[1])}'),
           ('➖ Quitados por haber pasado', rep['removed'], line),
           ('⚠️ Ya no aparecen en Ticketmaster (comprobar si se han cancelado)', rep['missing'], line)]
    for title, items, fn in sec:
        if items:
            out += [f'### {title} ({len(items)})'] + [fn(x) for x in items] + ['']
    if not any(items for _, items, _ in sec):
        out += ['Sin cambios en los conciertos publicados.', '']
    review = build_review(rep)
    if review:
        out += [review]
    if log:
        out += ['### Avisos'] + [f'- {x}' for x in log] + ['']
    return '\n'.join(out)


def build_review(rep):
    items = sorted(rep['review'].values(), key=lambda r: min(r['events']))
    if not items:
        return ''
    out = [f'### 🔍 Para revisar: posibles artistas rioplatenses ({len(items)})',
           'No se han publicado. Si son argentinos o uruguayos, añádelos a `tools/update/artists.json` '
           '(o pídeselo a Claude) y la próxima actualización publicará sus conciertos; si no, añádelos a `exclude`.', '']
    for r in items:
        info = r['info'] or {}
        if r['kind'] == 'ambiguous':
            why = f'vigilado, pero con nombre ambiguo: {info.get("note", "puede ser otro artista")}'
        else:
            flags = ''.join(FLAG.get(c, c) for c in info.get('countries', []))
            why = f'{flags} según {info.get("via", "?")}' + (f': «{info["desc"]}»' if info.get('desc') else '')
        out.append(f'- **{r["name"]}** — {why}')
        for (d, _), ev in sorted(r['events'].items()):
            out.append(f'  - {fdate(d)} · {ev["city"]} · {ev["venue"]} — [ficha]({ev["url"]})')
    return '\n'.join(out) + '\n'


# ── Principal ────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--report', help='escribe aquí el informe completo (Markdown)')
    ap.add_argument('--review', help='escribe aquí solo lo que necesita revisión (vacío si nada)')
    ap.add_argument('--tm-fixture', help='usar este JSON (lista de eventos de la API) en vez de llamar a Ticketmaster')
    ap.add_argument('--today', help='fecha de hoy AAAA-MM-DD (para pruebas)')
    ap.add_argument('--no-lookups', action='store_true', help='no consultar Wikidata ni MusicBrainz')
    ap.add_argument('--dry-run', action='store_true', help='no escribir data.js ni cache.json')
    a = ap.parse_args()

    today = a.today or dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date().isoformat()
    concerts, consts = read_data()
    artists = json.loads(ARTISTS.read_text(encoding='utf-8'))
    cache = json.loads(CACHE.read_text(encoding='utf-8')) if CACHE.exists() else {}
    log = []
    end = add_days(today, 365)

    if a.tm_fixture:
        raw = json.loads(Path(a.tm_fixture).read_text(encoding='utf-8'))
    else:
        key = tm_key()
        if not key:
            sys.exit('Falta la clave de Ticketmaster: variable TICKETMASTER_API_KEY o llavero '
                     '"rock-rioplatense-ticketmaster".')
        raw = tm_fetch(key, today, end, log)
    events = [tm_event(e) for e in raw if e.get('id')]
    print(f'Ticketmaster: {len(events)} eventos de música en España ({today} → {end})')

    clf = Classifier(artists, cache, today, lookups=not a.no_lookups, log=log)
    rep = merge(concerts, events, clf, today)
    consts.update(WINDOW_START=today, WINDOW_END=end, UPDATED=today)

    report = build_report(rep, {'tm': len(events), 'queries': clf.queries}, log, today)
    print(report)
    if a.report:
        Path(a.report).write_text(report, encoding='utf-8')
    if a.review:
        Path(a.review).write_text(build_review(rep), encoding='utf-8')
    if not a.dry_run:
        write_data(concerts, consts)
        CACHE.write_text(json.dumps(dict(sorted(cache.items())), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
