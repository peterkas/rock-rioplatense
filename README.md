# Rock Rioplatense

Conciertos de artistas argentinos y uruguayos (rock, pop, urbano, folk, cumbia, tango…) en cualquier ciudad de España durante los próximos 12 meses. App web instalable (PWA) publicada en GitHub Pages:

**https://peterkas.github.io/rock-rioplatense/**

## Instalar en el móvil

- **iPhone / iPad:** abre la URL en Safari → *Compartir* → *Añadir a pantalla de inicio*.
- **Android:** abre la URL en Chrome → *Instalar app*.

## Estructura

| Fichero | Qué es |
|---|---|
| `data.js` | **Datos**: conciertos (`concerts`) y fechas del periodo. Campos documentados al principio |
| `lib.js` | Fechas, géneros, países: lógica compartida por la página y el generador de `.ics` |
| `index.html` | La app: estilos, lógica y texto de novedades del pie |
| `tools/update/` | Tareas automáticas: `update.py`, `artists.json` (vigilados), `feeds.json` (medios), `news.json`, `review.json`, `cache.json` |
| `tools/build-ics.sh` | Valida `data.js` y genera `ics/` (un `.ics` por concierto). `ics/` no se sube: lo genera GitHub al publicar |
| `tools/test.sh` | Pruebas locales: validación + `.ics` + prueba de humo de la página (`./tools/test.sh [AAAA-MM-DD]`) |
| `.github/workflows/` | `actualizar.yml` (cada lunes: Ticketmaster → data.js → publicar) · `noticias.yml` (cada 3 horas: RSS de prensa rioplatense → revisión) · `publicar.yml` (valida, genera y publica en cada push) · `recordatorio.yml` (aviso si la actualización lleva 14+ días sin completarse) |
| `manifest.webmanifest`, `sw.js`, `icons/` | Instalación como app y funcionamiento sin conexión |

## Actualización automática

### Conciertos: cada lunes (`.github/workflows/actualizar.yml`)

`tools/update/update.py`:

1. Descarga de la **API oficial de Ticketmaster** (Discovery API) los conciertos de música en España de los próximos 12 meses.
2. Clasifica a cada artista con `tools/update/artists.json`:
   - **vigilados** → sus conciertos se añaden y publican solos (cancelados y aplazados se marcan; los pasados se quitan);
   - **ambiguos** (`"ambiguous": true`, p. ej. *Airbag*, que también es un grupo malagueño) → a revisión;
   - **desconocidos** → se consulta su país en **Wikidata** y **MusicBrainz** (APIs abiertas). Si es argentino o uruguayo, va a revisión: **nunca se publica sin confirmación**. Las consultas se guardan en `tools/update/cache.json`.
3. Valida, sube los cambios y, si cambian los conciertos, lanza **Publicar**.

Requiere el secret `TICKETMASTER_API_KEY` (Settings → Secrets and variables → Actions); sin él, no se tocan los conciertos. En un Mac, el script también lee la clave del llavero (servicio `rock-rioplatense-ticketmaster`).

### Noticias: cada 3 horas (`.github/workflows/noticias.yml`)

Lee los RSS (o sitemaps de noticias) de los medios listados en `tools/update/feeds.json`: argentinos y uruguayos (El Observador, Montevideo Portal, El País, la diaria, Indie Hoy, La Nación, Clarín, Página/12, Infobae) y prensa musical española (Efe Eme, Mondo Sonoro) y guarda en `tools/update/news.json` las que mencionan a un artista rioplatense, España (o una gira europea) y un concierto. Las palabras corrientes que también son nombres de artistas (`"commonWord": true`: *Trueno*, *Buitres*, *Airbag*…) solo cuentan escritas con mayúscula. No necesita clave. Se lee a menudo porque algunos RSS solo guardan los últimos 10–20 artículos.

Una vez al día lee también las **agendas municipales en datos abiertos** de Madrid (datos.madrid.es) y Barcelona (Open Data BCN): actividades de música cuyo **título** nombra a un artista vigilado o cuya descripción habla de músicos argentinos o uruguayos (también en catalán). Las que ya están publicadas en `data.js` se omiten. Sirven para los conciertos pequeños en centros culturales, que no vende Ticketmaster.

### Revisión

Todo lo que necesita una decisión humana (artistas detectados, nombres ambiguos y noticias) aparece en la incidencia **«Revisar artistas detectados»** (etiqueta `revisar`), que mantiene `tools/update/issue.sh`; se cierra sola cuando no queda nada. Para aceptar a un artista, añádelo a `artists` en `artists.json`; para descartarlo, a `exclude`. Las noticias no se publican nunca solas: si anuncian fechas, se añaden a mano.

### Probar sin tocar nada

- `python3 tools/update/update.py --news-only --dry-run` (noticias reales)
- `python3 tools/update/update.py --tm-fixture tools/update/tests/fixture-tm.json --today 2026-12-03 --dry-run --no-news` (Ticketmaster de ejemplo, sin clave)

## Actualizar a mano

1. En `data.js` (JSON estricto: comillas dobles), añade o cambia conciertos. Los `id` no se cambian nunca. No borres el campo `refs`.
2. `./tools/test.sh` y, si todo va bien, commit y push a `main`. **Publicar** valida, genera los `.ics` y publica; si la validación falla, no se publica nada.
