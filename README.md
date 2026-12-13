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
| `tools/update/` | Actualización: `ACTUALIZAR.md` (instrucciones de la actualización semanal), `update.py` (noticias y agendas), `artists.json` (vigilados), `feeds.json` (medios y agendas), `news.json` (pistas), `dismissed.json` (pistas ya revisadas) |
| `tools/build-ics.sh` | Valida `data.js` y genera `ics/` (un `.ics` por concierto). `ics/` no se sube: lo genera GitHub al publicar |
| `tools/test.sh` | Pruebas locales: validación + `.ics` + prueba de humo de la página (`./tools/test.sh [AAAA-MM-DD]`) |
| `.github/workflows/` | `integrar.yml` (valida la rama de la actualización semanal y la pasa a `main`) · `noticias.yml` (cada 3 horas: prensa y agendas → pistas) · `publicar.yml` (valida, genera y publica en cada push) · `recordatorio.yml` (aviso si la actualización lleva 14+ días sin completarse) |
| `manifest.webmanifest`, `sw.js`, `icons/` | Instalación como app y funcionamiento sin conexión |

## Actualización automática

### Conciertos: cada lunes a las 8:00 (rutina de Claude en la nube)

Una rutina de Claude Code («Rock Rioplatense · actualización semanal», en claude.ai/code/routines)
sigue [`tools/update/ACTUALIZAR.md`](tools/update/ACTUALIZAR.md):

1. quita los conciertos pasados y revisa los publicados en su fuente oficial (cancelaciones, aplazamientos, hora, precio);
2. busca conciertos nuevos de artistas argentinos y uruguayos en España: pistas de `news.json`, artistas de `artists.json`, búsquedas generales y carteles de festivales;
3. **solo añade lo confirmado en una fuente oficial** (artista, sala, festival, promotora, ticketera o ayuntamiento);
4. actualiza el periodo y la fecha de actualización y sube los cambios a una rama `claude/actualizacion-AAAA-MM-DD`.

El flujo **Integrar actualización** (`.github/workflows/integrar.yml`) comprueba que la rama solo toca
`data.js`, `artists.json` y `dismissed.json`, la valida con la prueba de humo, la pasa a `main`, lanza
**Publicar** y borra la rama. Si algo falla, `main` no cambia. El resumen de cada semana queda en el
mensaje del commit.

### Noticias y agendas: cada 3 horas (`.github/workflows/noticias.yml`)

`tools/update/update.py` lee los RSS (o sitemaps de noticias) de los medios listados en `tools/update/feeds.json`: argentinos y uruguayos (El Observador, Montevideo Portal, El País, la diaria, Indie Hoy, La Nación, Clarín, Página/12, Infobae) y prensa musical española (Efe Eme, Mondo Sonoro) y guarda en `tools/update/news.json` las que mencionan a un artista rioplatense, España (o una gira europea) y un concierto. Las palabras corrientes que también son nombres de artistas (`"commonWord": true`: *Trueno*, *Buitres*, *Airbag*…) solo cuentan escritas con mayúscula y sueltas (no dentro de otro nombre, como *The Brian Jonestown Massacre*). No necesita clave. Se lee a menudo porque algunos RSS solo guardan los últimos 10–20 artículos.

Una vez al día lee también las **agendas municipales en datos abiertos** de Madrid (datos.madrid.es) y Barcelona (Open Data BCN): actividades de música cuyo **título** nombra a un artista vigilado o cuya descripción habla de músicos argentinos o uruguayos (también en catalán). Las que ya están publicadas en `data.js` se omiten.

Estas pistas **no se publican solas**: las revisa la actualización semanal, que anota en `dismissed.json` las ya resueltas para que no vuelvan. Mientras tanto aparecen en la incidencia **«Revisar artistas detectados»** (etiqueta `revisar`), que mantiene `tools/update/issue.sh` y se cierra sola cuando no queda nada.

### Red de seguridad

`recordatorio.yml` (lunes por la tarde) abre una incidencia si `UPDATED` tiene 14 días o más, es decir, si la actualización semanal lleva dos semanas sin completarse.

### Probar sin tocar nada

- `python3 tools/update/update.py --dry-run` (noticias y agendas reales, sin escribir nada)

## Actualizar a mano

1. En `data.js` (JSON estricto: comillas dobles), añade o cambia conciertos. Los `id` no se cambian nunca. No borres el campo `refs`.
2. `./tools/test.sh` y, si todo va bien, commit y push a `main`. **Publicar** valida, genera los `.ics` y publica; si la validación falla, no se publica nada.
