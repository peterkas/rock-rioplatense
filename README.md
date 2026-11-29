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
| `.github/workflows/` | `publicar.yml` (valida, genera y publica en cada push) · `recordatorio.yml` (aviso si los datos tienen 14+ días) |
| `manifest.webmanifest`, `sw.js`, `icons/` | Instalación como app y funcionamiento sin conexión |

## Actualizar

1. En `data.js`, añade, cambia o quita conciertos y actualiza `WINDOW_START`, `WINDOW_END` (+12 meses) y `UPDATED`. En `index.html`, el texto de novedades del pie.
   - Un concierto = una fecha en una ciudad. Los `id` no se cambian nunca (rompen enlaces compartidos y calendarios).
   - Solo conciertos confirmados en una ficha de venta o en la web del recinto/artista. Nada inventado: lo que no diga la fuente, no se pone.
2. `./tools/test.sh` y, si todo va bien, commit y push a `main`. El flujo **Publicar** valida, genera los `.ics` y publica; si la validación falla, no se publica nada.
