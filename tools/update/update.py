#!/usr/bin/env python3
"""Actualización automática de Rock Rioplatense.

Modo semanal (por defecto):
 1. Ticketmaster (API oficial Discovery): conciertos de música en España a 12 meses.
 2. Clasifica a cada artista con tools/update/artists.json:
    vigilados -> sus conciertos se añaden solos; "ambiguous" -> a revisión; "exclude" -> fuera;
    desconocidos -> país según Wikidata y, si no aparece, MusicBrainz (caché en cache.json).
    Los argentinos/uruguayos detectados van a revisión; nunca se publican solos.
 3. Fusiona con data.js: nuevos, cancelados/aplazados, hora y precio que falten, quita los pasados,
    periodo = hoy + 12 meses. Guarda lo pendiente de revisión en review.json.
 Sin clave de Ticketmaster, se salta este paso (y no toca data.js) y solo revisa noticias.

Noticias (siempre; solas con --news-only):
 Lee los RSS / sitemaps de noticias de medios argentinos y uruguayos (feeds.json) y guarda en
 news.json las noticias que mencionan a un artista rioplatense, España y un concierto o gira.
 Nunca se publican solas: van a la incidencia de revisión.

--issue FICHERO escribe el texto de la incidencia «Revisar artistas detectados» (vacío si no hay
nada pendiente). Solo usa la biblioteca estándar. Clave de Ticketmaster: variable
TICKETMASTER_API_KEY o, en un Mac, el llavero (servicio "rock-rioplatense-ticketmaster").
"""
import argparse
import datetime as dt
import email.utils
import html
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
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / 'data.js'
ARTISTS, CACHE, FEEDS = HERE / 'artists.json', HERE / 'cache.json', HERE / 'feeds.json'
NEWS, REVIEW = HERE / 'news.json', HERE / 'review.json'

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

# Noticias: España (o gira europea) + concierto. Se aplican al texto normalizado (sin tildes).
SPAIN_RE = re.compile(r'\b(espana|espanola|espanoles|madrid|barcelona|valencia|sevilla|bilbao|malaga|zaragoza|murcia|alicante|'
                      r'palma de mallorca|mallorca|ibiza|granada|cordoba espana|a coruna|coruna|vigo|santiago de compostela|gijon|'
                      r'oviedo|santander|pamplona|valladolid|salamanca|tenerife|gran canaria|benidorm|marbella|gira europea|'
                      r'gira por europa|tour europeo|europe tour|europa 20\d\d)\b')
SHOW_RE = re.compile(r'\b(gira|giras|concierto|conciertos|recital|recitales|show|shows|tour|festival|fechas|escenario|'
                     r'actuara|actuaran|se presentara|se presentaran|tocara|tocaran|entradas)\b')
RIO_WORD_RE = re.compile(r'\b(argentin[oa]s?|argenti|argentines|urugua[yi][oa]?s?|uruguaians?|rioplatenses?)\b')
# Sin artista vigilado, la noticia tiene que hablar claramente de música en directo.
GIG_RE = re.compile(r'\b(concierto|conciertos|concert|concerts|recital|recitales|gira|giras|tour)\b')
MUSIC_WORD_RE = re.compile(r'\b(musica|musico|musicos|musical|banda|bandas|cantante|cantantes|cantautor|cantautora|rapero|rapera|'
                           r'trap|rock|cumbia|cuarteto|tango|candombe|murga|folclore|folklore|disco|album|orquesta|dj)\b')
NEWS_MAX_AGE_DAYS, NEWS_KEEP_DAYS = 21, 45
# Tipos de actividad musicales en la agenda de Madrid; el resto solo cuenta si el título dice concierto/recital.
MADRID_MUSIC_RE = re.compile(r'Musica|Concierto|Jazz|Gospel|Flamenco|Rock|Pop|Clasica|Opera|Zarzuela')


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


def load_json(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def save_json(path, obj, indent=1):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=indent) + '\n', encoding='utf-8')


_last_call = {}


def http_get(url, params=None, min_interval=0.3, retries=4, accept='application/json'):
    """GET con User-Agent identificable, espaciado por host y reintentos ante 429/5xx."""
    host = urllib.parse.urlsplit(url).netloc
    full = url + ('?' + urllib.parse.urlencode(params) if params else '')
    for attempt in range(retries):
        wait = _last_call.get(host, 0) + min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call[host] = time.monotonic()
        req = urllib.request.Request(full, headers={'User-Agent': UA, 'Accept': accept})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 * 2 ** attempt)
                continue
            # Nunca se incluye la URL en el error: puede contener la clave de la API.
            raise RuntimeError(f'{host}: HTTP {e.code}') from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < retries - 1:
                time.sleep(2 * 2 ** attempt)
                continue
            raise RuntimeError(f'{host}: {getattr(e, "reason", e)}') from None


def http_json(url, params, min_interval=0.3):
    return json.loads(http_get(url, params, min_interval))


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
        self.watch, self.ambiguous = {}, {}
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


def review_items(rep):
    """Lo pendiente de revisión, en un formato que se puede guardar en review.json."""
    items = []
    for r in sorted(rep['review'].values(), key=lambda r: min(r['events'])):
        info = r['info'] or {}
        if r['kind'] == 'ambiguous':
            why = f'vigilado, pero con nombre ambiguo: {info.get("note", "puede ser otro artista")}'
        else:
            flags = ''.join(FLAG.get(c, c) for c in info.get('countries', []))
            why = f'{flags} según {info.get("via", "?")}' + (f': «{info["desc"]}»' if info.get('desc') else '')
        items.append({'name': r['name'], 'why': why, 'events': [
            {'date': d, 'city': ev['city'], 'venue': ev['venue'], 'url': ev['url']} for (d, _), ev in sorted(r['events'].items())]})
    return items


# ── Noticias (RSS / sitemaps de noticias) ────────────────────────────────────

A = '{http://www.w3.org/2005/Atom}'
SM = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
NW = '{http://www.google.com/schemas/sitemap-news/0.9}'


def parse_date(s):
    s = (s or '').strip()
    if not s:
        return None
    try:
        return email.utils.parsedate_to_datetime(s).date().isoformat()
    except (TypeError, ValueError):
        pass
    m = re.match(r'(\d{4}-\d{2}-\d{2})', s)
    return m.group(1) if m else None


def clean(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', html.unescape(s or '')))).strip()


def parse_feed(raw, kind):
    root = ET.fromstring(raw)
    out = []
    if kind == 'news-sitemap':
        for u in root.findall(f'{SM}url'):
            out.append({'title': clean(u.findtext(f'{NW}news/{NW}title')), 'link': (u.findtext(f'{SM}loc') or '').strip(),
                        'date': parse_date(u.findtext(f'{NW}news/{NW}publication_date') or u.findtext(f'{SM}lastmod')), 'text': ''})
        return out
    for it in root.iter('item'):
        out.append({'title': clean(it.findtext('title')), 'link': (it.findtext('link') or '').strip(),
                    'date': parse_date(it.findtext('pubDate') or it.findtext('{http://purl.org/dc/elements/1.1/}date')),
                    'text': clean(it.findtext('description'))[:1500]})
    for it in root.iter(f'{A}entry'):
        link = next((l.get('href') for l in it.findall(f'{A}link') if l.get('rel', 'alternate') == 'alternate'), '')
        out.append({'title': clean(it.findtext(f'{A}title')), 'link': link or '',
                    'date': parse_date(it.findtext(f'{A}published') or it.findtext(f'{A}updated')),
                    'text': clean(it.findtext(f'{A}summary') or it.findtext(f'{A}content'))[:1500]})
    return out


PRECEDING_NAME_RE = re.compile(r'[\wÀ-ÿ,][ \t]+[A-ZÀ-Ý][\wÀ-ÿ]*[ \t]+$')


def cased_hit(rx, raw):
    """Coincidencia de un nombre que es palabra corriente («Massacre», «Trueno»), salvo si va pegada a
    otra palabra con mayúscula delante que no abre la frase: entonces forma parte de un nombre más largo
    («The Brian Jonestown Massacre»). «Vuelve Massacre…» o «Concierto de Massacre» sí cuentan."""
    for m in rx.finditer(raw):
        if not PRECEDING_NAME_RE.search(raw[max(0, m.start() - 40):m.start()]):
            return True
    return False


class NewsMatcher:
    def __init__(self, artists):
        self.plain, self.cased = [], []
        for a in artists['artists']:
            for n in [a['name'], *a.get('aliases', [])]:
                if a.get('commonWord') and n == a['name']:
                    # Palabra corriente: solo cuenta escrita tal cual, con mayúscula.
                    self.cased.append((re.compile(rf'(?<![\wÀ-ÿ]){re.escape(n)}(?![\wÀ-ÿ])'), a['name']))
                elif len(norm(n)) >= 3:
                    self.plain.append((re.compile(rf'\b{re.escape(norm(n))}\b'), a['name']))

    def match(self, title, text):
        raw = f'{title} \n {text}'
        t = norm(raw)
        if not (SPAIN_RE.search(t) and SHOW_RE.search(t)):
            return None
        found = sorted({name for rx, name in self.plain if rx.search(t)} | {name for rx, name in self.cased if cased_hit(rx, raw)})
        if found:
            return found
        if RIO_WORD_RE.search(t) and GIG_RE.search(t) and MUSIC_WORD_RE.search(t):
            return ['(artista argentino o uruguayo sin identificar)']
        return None

    def match_agenda(self, title, text):
        """Actividad de una agenda municipal (ya en España y de música). El artista tiene que estar en el
        TÍTULO: en las descripciones largas salen nombres de pila y colaboraciones («ha tocado con…»).
        La descripción solo sirve para detectar «argentino/uruguayo»."""
        t = norm(title)
        found = sorted({name for rx, name in self.plain if rx.search(t)} | {name for rx, name in self.cased if cased_hit(rx, title)})
        if found:
            return found
        return ['(artista argentino o uruguayo sin identificar)'] if RIO_WORD_RE.search(norm(f'{title} {text}')) else None


def scan_news(feeds, artists, news, today, log):
    """Añade a news['items'] las noticias nuevas que encajan. Devuelve las nuevas."""
    matcher = NewsMatcher(artists)
    known = {i['link'] for i in news.get('items', [])}
    oldest = add_days(today, -NEWS_MAX_AGE_DAYS)
    new = []
    for f in feeds['feeds']:
        try:
            items = parse_feed(http_get(f['url'], min_interval=1.0, accept='application/rss+xml, application/xml, text/xml, */*'),
                               f.get('type', 'rss'))
        except (RuntimeError, ET.ParseError) as e:
            log.append(f'Noticias: no se ha podido leer {f["name"]} ({e})')
            continue
        for it in items:
            if not it['link'] or it['link'] in known or (it['date'] and it['date'] < oldest):
                continue
            artists_found = matcher.match(it['title'], it['text'])
            if not artists_found:
                continue
            entry = {'title': it['title'], 'link': it['link'], 'source': f['name'], 'country': f.get('country', ''),
                     'date': it['date'] or today, 'artists': artists_found, 'found': today}
            news.setdefault('items', []).append(entry); known.add(it['link']); new.append(entry)
    prune_news(news, today)
    return new


def prune_news(news, today):
    cutoff = add_days(today, -NEWS_KEEP_DAYS)
    keep = [i for i in news.get('items', [])
            if (i.get('end', i['date']) >= today if i.get('kind') == 'agenda' else i['found'] >= cutoff)]
    news['items'] = sorted(keep, key=lambda i: (i['date'], i['found']), reverse=True)


# ── Agendas municipales (datos abiertos oficiales) ───────────────────────────

BCN_SQL = 'https://opendata-ajuntament.barcelona.cat/data/api/action/datastore_search_sql'


def agenda_madrid(src, today):
    d = json.loads(http_get(src['url'], min_interval=1.0))
    out = []
    for x in d.get('@graph', []):
        start, end = (x.get('dtstart') or '')[:10], (x.get('dtend') or x.get('dtstart') or '')[:10]
        if not start or end < today:
            continue
        text = clean(x.get('description'))
        kind = (x.get('@type') or '').rsplit('/', 1)[-1]
        if not (MADRID_MUSIC_RE.search(kind) or GIG_RE.search(norm(x.get('title', '')))):
            continue
        out.append({'title': clean(x.get('title')), 'text': text, 'start': start, 'end': end,
                    'time': (x.get('time') or '').strip(), 'place': clean(x.get('event-location')),
                    'link': x.get('link') or x.get('@id', '')})
    return out


def agenda_barcelona(src, today):
    sql = (f'SELECT DISTINCT ON (register_id) register_id, name, start_date, end_date, addresses_place, body '
           f'FROM "{src["resource"]}" WHERE secondary_filters_fullpath ILIKE \'%Música%\' AND end_date >= \'{today}\' '
           f'ORDER BY register_id LIMIT 5000')
    rows = json.loads(http_get(BCN_SQL, {'sql': sql}, min_interval=1.0))['result']['records']
    out = []
    for r in rows:
        rid = (r.get('register_id') or '').lstrip('\ufeff').strip()
        out.append({'title': clean(r.get('name')), 'text': clean(r.get('body'))[:3000],
                    'start': (r.get('start_date') or '')[:10], 'end': (r.get('end_date') or '')[:10], 'time': '',
                    'place': clean(r.get('addresses_place')), 'link': f'https://guia.barcelona.cat/es/detall/_{rid}.html'})
    return out


AGENDA_READERS = {'madrid-datos': agenda_madrid, 'bcn-datos': agenda_barcelona}


def scan_agendas(cfg, artists, news, today, log, force=False):
    """Una vez al día: actividades de música de las agendas municipales que mencionan a un
    artista rioplatense (o «argentino/uruguayo»). Devuelve las nuevas."""
    if not force and news.get('agendas_checked') == today:
        return []
    matcher = NewsMatcher(artists)
    known = {i['link'] for i in news.get('items', [])}
    published = read_data()[0]
    published_links = {c.get('url') for c in published}
    news['items'] = [i for i in news.get('items', []) if i['link'] not in published_links]
    new = []
    for src in cfg.get('agendas', []):
        try:
            acts = AGENDA_READERS[src['type']](src, today)
        except (RuntimeError, KeyError, ValueError) as e:
            log.append(f'Agendas: no se ha podido leer {src["name"]} ({e})')
            continue
        for a in acts:
            if not a['link'] or a['link'] in known or a['link'] in published_links or not a['start']:
                continue
            found = matcher.match_agenda(a['title'], a['text'])
            if not found:
                continue
            end = a['end'] or a['start']
            if any(norm(c['artist']) in {norm(f) for f in found} and a['start'] <= c['date'] <= end for c in published):
                continue  # ya está publicado en data.js
            entry = {'kind': 'agenda', 'title': a['title'], 'link': a['link'], 'source': src['name'], 'country': 'ES',
                     'date': max(a['start'], today), 'end': a['end'] or a['start'], 'place': a['place'],
                     'artists': found, 'found': today}
            news.setdefault('items', []).append(entry); known.add(a['link']); new.append(entry)
    news['agendas_checked'] = today
    prune_news(news, today)
    return new


# ── Informes ─────────────────────────────────────────────────────────────────

WD = ['lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom']
MO = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
FLAG = {'AR': '🇦🇷', 'UY': '🇺🇾', 'MX': '🇲🇽', 'ES': '🇪🇸'}


def fdate(d, weekday=True):
    x = dt.date.fromisoformat(d)
    return (f'{WD[x.weekday()]} ' if weekday else '') + f'{x.day} {MO[x.month - 1]} {x.year}'


def line(c):
    return (f'- **{c["artist"]}** — {fdate(c["date"])}{" · " + c["time"] if c.get("time") else ""} · '
            f'{c["city"]} · {c["venue"]}' + (f' — [entradas]({c["url"]})' if c.get('url') else ''))


def agenda_line(n):
    when = fdate(n['date']) + (f' → {fdate(n["end"], False)}' if n.get('end') and n['end'] != n['date'] else '')
    return (f'- {when} · [{n["title"]}]({n["link"]}){" · " + n["place"] if n.get("place") else ""} — '
            f'{n["source"]} · 🎯 {", ".join(n["artists"])}')


def render_agendas(items, title):
    if not items:
        return ''
    return '\n'.join([f'### 🗓️ {title} ({len(items)})',
                      'Actividades de música de las agendas municipales (datos abiertos) que mencionan a un artista rioplatense '
                      'o a músicos argentinos o uruguayos. Si encajan, se pueden añadir a mano a `data.js` (o pedírselo a Claude).', '']
                     + [agenda_line(n) for n in sorted(items, key=lambda n: n['date'])]) + '\n'


def news_line(n):
    return (f'- [{n["title"]}]({n["link"]}) — {FLAG.get(n.get("country"), "")} {n["source"]} · {fdate(n["date"], False)}'
            f' · 🎯 {", ".join(n["artists"])}')


def render_review(items):
    if not items:
        return ''
    out = [f'### 🔍 Posibles artistas rioplatenses con conciertos en España ({len(items)})',
           'No se han publicado. Si son argentinos o uruguayos, añádelos a `tools/update/artists.json` '
           '(o pídeselo a Claude) y la próxima actualización publicará sus conciertos; si no, añádelos a `exclude`.', '']
    for r in items:
        out.append(f'- **{r["name"]}** — {r["why"]}')
        out += [f'  - {fdate(e["date"])} · {e["city"]} · {e["venue"]} — [ficha]({e["url"]})' for e in r['events']]
    return '\n'.join(out) + '\n'


def render_news(items, title):
    if not items:
        return ''
    return '\n'.join([f'### 📰 {title} ({len(items)})',
                      'Noticias de medios argentinos y uruguayos que mencionan a un artista rioplatense, España y un concierto o gira. '
                      'Si anuncian fechas, se pueden añadir a mano a `data.js` (o pedírselo a Claude).', '']
                     + [news_line(n) for n in items]) + '\n'


def render_issue(review, news):
    items = news.get('items', [])
    parts = [render_review(review.get('items', [])),
             render_news([i for i in items if i.get('kind') != 'agenda'], 'Noticias sobre giras por España'),
             render_agendas([i for i in items if i.get('kind') == 'agenda'], 'En agendas municipales')]
    parts = [p for p in parts if p]
    if not parts:
        return ''
    return ('Esta incidencia la mantienen las tareas automáticas «Actualizar (semanal)» y «Noticias». '
            '**Nada de lo que aparece aquí se ha publicado.**\n\n' + '\n'.join(parts))


def build_report(rep, stats, new_news, review, log, today, tm_ran):
    out = [f'## Actualización automática — {fdate(today)}', '']
    if tm_ran:
        out += [f'Fuente: API oficial de Ticketmaster ({stats["tm"]} eventos de música en España revisados). '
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
        if review:
            out += [render_review(review)]
    else:
        out += ['Sin clave de Ticketmaster: no se han revisado los conciertos (data.js no cambia). Solo se han leído las noticias.', '']
    out += [render_news([n for n in new_news if n.get('kind') != 'agenda'], 'Noticias nuevas') or 'Ninguna noticia nueva sobre giras por España.\n']
    out += [render_agendas([n for n in new_news if n.get('kind') == 'agenda'], 'Nuevas en agendas municipales')]
    if log:
        out += ['### Avisos'] + [f'- {x}' for x in log] + ['']
    return '\n'.join(out)


# ── Principal ────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--news-only', action='store_true', help='solo leer las noticias (no consulta Ticketmaster)')
    ap.add_argument('--report', help='escribe aquí el informe (Markdown)')
    ap.add_argument('--issue', help='escribe aquí el texto de la incidencia de revisión (vacío si no hay nada)')
    ap.add_argument('--tm-fixture', help='usar este JSON (lista de eventos de la API) en vez de llamar a Ticketmaster')
    ap.add_argument('--today', help='fecha de hoy AAAA-MM-DD (para pruebas)')
    ap.add_argument('--no-lookups', action='store_true', help='no consultar Wikidata ni MusicBrainz')
    ap.add_argument('--no-news', action='store_true', help='no leer las noticias ni las agendas')
    ap.add_argument('--force-agendas', action='store_true', help='leer las agendas aunque ya se hayan leído hoy')
    ap.add_argument('--dry-run', action='store_true', help='no escribir ningún fichero del repositorio')
    a = ap.parse_args()

    today = a.today or dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date().isoformat()
    artists = load_json(ARTISTS, {})
    news = load_json(NEWS, {'items': []})
    review = load_json(REVIEW, {'items': []})
    log = []

    feeds_cfg = load_json(FEEDS, {'feeds': []})
    new_news = [] if a.no_news else scan_news(feeds_cfg, artists, news, today, log)
    new_agenda = [] if a.no_news else scan_agendas(feeds_cfg, artists, news, today, log, force=a.force_agendas)
    print(f'Noticias: {len(new_news)} nuevas · Agendas: {len(new_agenda)} nuevas · {len(news["items"])} en seguimiento')
    new_news = new_news + new_agenda

    rep, stats, tm_ran = None, {'tm': 0, 'queries': 0}, False
    if not a.news_only:
        key = None if a.tm_fixture else tm_key()
        if a.tm_fixture or key:
            concerts, consts = read_data()
            cache = load_json(CACHE, {})
            end = add_days(today, 365)
            raw = json.loads(Path(a.tm_fixture).read_text(encoding='utf-8')) if a.tm_fixture else tm_fetch(key, today, end, log)
            events = [tm_event(e) for e in raw if e.get('id')]
            print(f'Ticketmaster: {len(events)} eventos de música en España ({today} → {end})')
            clf = Classifier(artists, cache, today, lookups=not a.no_lookups, log=log)
            rep = merge(concerts, events, clf, today)
            consts.update(WINDOW_START=today, WINDOW_END=end, UPDATED=today)
            review = {'generated': today, 'items': review_items(rep)}
            stats, tm_ran = {'tm': len(events), 'queries': clf.queries}, True
            if not a.dry_run:
                write_data(concerts, consts)
                save_json(CACHE, dict(sorted(cache.items())))
                save_json(REVIEW, review, indent=1)
        else:
            print('Sin clave de Ticketmaster (TICKETMASTER_API_KEY): no se revisan los conciertos esta vez.')

    if not a.dry_run:
        save_json(NEWS, news, indent=1)
    report = build_report(rep, stats, new_news, review['items'] if tm_ran else [], log, today, tm_ran) if not a.news_only \
        else ((render_news([n for n in new_news if n.get('kind') != 'agenda'], 'Noticias nuevas') or 'Ninguna noticia nueva.\n')
              + render_agendas([n for n in new_news if n.get('kind') == 'agenda'], 'Nuevas en agendas municipales')
              + ''.join(f'- {x}\n' for x in log))
    print(report)
    if a.report:
        Path(a.report).write_text(report, encoding='utf-8')
    if a.issue:
        Path(a.issue).write_text(render_issue(review, news), encoding='utf-8')


if __name__ == '__main__':
    main()
