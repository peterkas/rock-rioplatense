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
| `tools/build-ics.sh` | Valida `data.js` y genera `ics/` (un `.ics` por concierto). `ics/` no se sube: lo genera GitHub al publicar |
| `tools/test.sh` | Pruebas locales: validación + `.ics` + prueba de humo de la página (`./tools/test.sh [AAAA-MM-DD]`) |
| `.github/workflows/` | `actualizar.yml` (cada lunes: Ticketmaster → data.js → publicar) · `publicar.yml` (valida, genera y publica en cada push) · `recordatorio.yml` (aviso si la actualización lleva 14+ días sin completarse) |
| `manifest.webmanifest`, `sw.js`, `icons/` | Instalación como app y funcionamiento sin conexión |

## Actualización automática (cada lunes)

`.github/workflows/actualizar.yml` ejecuta `tools/update/update.py`, que:

1. Descarga de la **API oficial de Ticketmaster** (Discovery API) los conciertos de música en España de los próximos 12 meses.
2. Clasifica a cada artista con `tools/update/artists.json`:
   - **vigilados** → sus conciertos se añaden y publican solos (cancelados y aplazados se marcan; los pasados se quitan);
   - **ambiguos** (`"ambiguous": true`, p. ej. *Airbag*, que también es un grupo malagueño) → a revisión;
   - **desconocidos** → se consulta su país en **Wikidata** y **MusicBrainz** (APIs abiertas). Si es argentino o uruguayo, va a revisión: **nunca se publica sin confirmación**. Las consultas se guardan en `tools/update/cache.json`.
3. Valida, sube los cambios y lanza **Publicar**.
4. Lo que necesita revisión aparece en la incidencia **«Revisar artistas detectados»** (etiqueta `revisar`). Para aceptar a un artista, añádelo a `artists` en `artists.json`; para descartarlo, a `exclude`.

Requiere el secret `TICKETMASTER_API_KEY` (Settings → Secrets and variables → Actions). En un Mac, el script también lee la clave del llavero (servicio `rock-rioplatense-ticketmaster`).

Probar sin tocar nada: `python3 tools/update/update.py --dry-run` (o `--tm-fixture tools/update/tests/fixture-tm.json --today 2026-12-03 --dry-run` sin clave).

## Actualizar a mano

1. En `data.js` (JSON estricto: comillas dobles), añade o cambia conciertos. Los `id` no se cambian nunca. No borres el campo `refs`.
2. `./tools/test.sh` y, si todo va bien, commit y push a `main`. **Publicar** valida, genera los `.ics` y publica; si la validación falla, no se publica nada.
