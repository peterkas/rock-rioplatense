#!/usr/bin/env python3
"""Lectura automática de noticias y agendas para Rock Rioplatense (tarea «Noticias», cada 3 horas).

 - Noticias: lee los RSS / sitemaps de noticias de medios argentinos, uruguayos y españoles
   (feeds.json) y guarda en news.json las que mencionan a un artista rioplatense (artists.json),
   España y un concierto o gira.
 - Agendas: una vez al día lee las agendas municipales en datos abiertos (Madrid y Barcelona) y
   guarda las actividades de música de artistas rioplatenses.
 Nada se publica solo: news.json alimenta la incidencia «Revisar artistas detectados» y la
 actualización semanal de los conciertos (que hace Claude, ver README), que lo verifica en la
 fuente oficial antes de añadirlo a data.js.

--issue FICHERO escribe el texto de esa incidencia (vacío si no hay nada pendiente).
read_data / write_data sirven para editar data.js conservando su formato. Solo biblioteca estándar.
"""
import argparse
import datetime as dt
import email.utils
import html
import json
import re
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
ARTISTS, FEEDS, NEWS = HERE / 'artists.json', HERE / 'feeds.json', HERE / 'news.json'
# Pistas ya revisadas por la actualización semanal ({enlace: fecha}); solo la escribe esa actualización.
DISMISSED = HERE / 'dismissed.json'

UA = 'RockRioplatense/1.0 ( https://github.com/peterkas/rock-rioplatense )'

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


# ── data.js ──────────────────────────────────────────────────────────────────

FIELD_ORDER = ['id', 'artist', 'country', 'genre', 'date', 'time', 'city', 'region', 'venue',
               'price', 'tour', 'note', 'status', 'url', 'source', 'refs']

HEADER = """// Datos de Rock Rioplatense: conciertos de artistas argentinos y uruguayos en España.
//
// FORMATO: la lista `concerts` está en JSON estricto (comillas dobles, sin comas al final)
// porque se edita con tools/update/update.py (write_data). Si la editas a mano, respeta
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
//   refs      (opcional) identificadores en las fuentes ("mad:<id>", "bcn:<id>" de las agendas municipales), para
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
            '// ── Periodo cubierto (lo cambia la actualización semanal) ──\n'
            f"const WINDOW_START = '{consts['WINDOW_START']}';   // primer día del periodo cubierto\n"
            f"const WINDOW_END   = '{consts['WINDOW_END']}';   // último día (12 meses)\n"
            f"const UPDATED      = '{consts['UPDATED']}';   // fecha de la última revisión de fuentes\n"
            f"const STALE_AFTER_DAYS = {consts['STALE_AFTER_DAYS']};         // a partir de cuántos días se avisa de que los datos son antiguos\n")
    path.write_text(body, encoding='utf-8')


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
    known = {i['link'] for i in news.get('items', [])} | set(load_json(DISMISSED, {}))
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
    """Quita las noticias viejas, las actividades ya terminadas y las pistas que la actualización
    semanal ya ha revisado (dismissed.json: añadidas a data.js o descartadas)."""
    cutoff = add_days(today, -NEWS_KEEP_DAYS)
    dismissed = load_json(DISMISSED, {})
    keep = [i for i in news.get('items', []) if i['link'] not in dismissed and
            (i.get('end', i['date']) >= today if i.get('kind') == 'agenda' else i['found'] >= cutoff)]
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
    known = {i['link'] for i in news.get('items', [])} | set(load_json(DISMISSED, {}))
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


def agenda_line(n):
    when = fdate(n['date']) + (f' → {fdate(n["end"], False)}' if n.get('end') and n['end'] != n['date'] else '')
    return (f'- {when} · [{n["title"]}]({n["link"]}){" · " + n["place"] if n.get("place") else ""} — '
            f'{n["source"]} · 🎯 {", ".join(n["artists"])}')


def render_agendas(items, title):
    if not items:
        return ''
    return '\n'.join([f'### 🗓️ {title} ({len(items)})',
                      'Actividades de música de las agendas municipales (datos abiertos) que mencionan a un artista rioplatense '
                      'o a músicos argentinos o uruguayos. Si encajan, se pueden añadir a mano a `data.js` (la actualización semanal lo revisa).', '']
                     + [agenda_line(n) for n in sorted(items, key=lambda n: n['date'])]) + '\n'


def news_line(n):
    return (f'- [{n["title"]}]({n["link"]}) — {FLAG.get(n.get("country"), "")} {n["source"]} · {fdate(n["date"], False)}'
            f' · 🎯 {", ".join(n["artists"])}')


def render_news(items, title):
    if not items:
        return ''
    return '\n'.join([f'### 📰 {title} ({len(items)})',
                      'Noticias de medios argentinos y uruguayos que mencionan a un artista rioplatense, España y un concierto o gira. '
                      'Si anuncian fechas, se pueden añadir a mano a `data.js` (la actualización semanal lo revisa).', '']
                     + [news_line(n) for n in items]) + '\n'


def render_issue(news):
    items = news.get('items', [])
    parts = [render_news([i for i in items if i.get('kind') != 'agenda'], 'Noticias sobre giras por España'),
             render_agendas([i for i in items if i.get('kind') == 'agenda'], 'En agendas municipales')]
    parts = [p for p in parts if p]
    if not parts:
        return ''
    return ('Esta incidencia la mantiene la tarea automática «Noticias». **Nada de lo que aparece aquí se ha publicado.** '
            'La actualización semanal de los conciertos (Claude) revisa estas pistas y añade las que confirme en la fuente oficial.\n\n' + '\n'.join(parts))


# ── Principal ────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--report', help='escribe aquí el informe (Markdown)')
    ap.add_argument('--issue', help='escribe aquí el texto de la incidencia de revisión (vacío si no hay nada)')
    ap.add_argument('--today', help='fecha de hoy AAAA-MM-DD (para pruebas)')
    ap.add_argument('--force-agendas', action='store_true', help='leer las agendas aunque ya se hayan leído hoy')
    ap.add_argument('--dry-run', action='store_true', help='no escribir ningún fichero del repositorio')
    a = ap.parse_args()

    today = a.today or dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date().isoformat()
    artists = load_json(ARTISTS, {})
    news = load_json(NEWS, {'items': []})
    log = []

    feeds_cfg = load_json(FEEDS, {'feeds': []})
    new_news = scan_news(feeds_cfg, artists, news, today, log)
    new_agenda = scan_agendas(feeds_cfg, artists, news, today, log, force=a.force_agendas)
    print(f'Noticias: {len(new_news)} nuevas · Agendas: {len(new_agenda)} nuevas · {len(news["items"])} en seguimiento')

    if not a.dry_run:
        save_json(NEWS, news, indent=1)
    report = ((render_news(new_news, 'Noticias nuevas') or 'Ninguna noticia nueva.\n')
              + render_agendas(new_agenda, 'Nuevas en agendas municipales')
              + ''.join(f'- {x}\n' for x in log))
    print(report)
    if a.report:
        Path(a.report).write_text(report, encoding='utf-8')
    if a.issue:
        Path(a.issue).write_text(render_issue(news), encoding='utf-8')


if __name__ == '__main__':
    main()
