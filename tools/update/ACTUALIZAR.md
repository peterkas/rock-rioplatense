# Actualización semanal de Rock Rioplatense

Instrucciones para el agente de Claude que actualiza los conciertos cada lunes (rutina en la nube).
Trabajas solo, sin nadie a quien preguntar: si algo no se puede confirmar, no se publica.

## Qué es

La web https://peterkas.github.io/rock-rioplatense/ lista conciertos de **artistas argentinos y
uruguayos** (cualquier género: rock, pop, urbano, folk, cumbia, tango…) en **cualquier ciudad de
España** durante los **próximos 12 meses**. Los datos están en `data.js` (los campos están
documentados al principio del fichero; géneros y países válidos en `lib.js`: `GENRES`, `COUNTRIES`).

## Reglas

- **Solo se publica lo confirmado en una fuente oficial**: web o redes oficiales del artista, de
  la sala, del festival o de la promotora, ticketera oficial (Ticketmaster, Entradas.com, DICE,
  Wegow, Enterticket, Giglon, El Corte Inglés…) o agenda de un ayuntamiento. Una noticia o un
  agregador sirven como pista, nunca como fuente única. El `url` de cada concierto apunta a esa
  ficha oficial (https siempre que exista).
- La nacionalidad tiene que estar clara (Wikipedia, web del artista o la propia ficha). Si un
  nombre puede ser otro artista (`"ambiguous": true` en `artists.json`), comprueba que el concierto
  es del rioplatense.
- **No uses** laganzua.net ni jenesaispop.com: bloquean a los agentes de Anthropic en su
  robots.txt. Si una web no deja leerse con WebFetch, no intentes saltártelo.
- Usa WebSearch y WebFetch para internet (el terminal de la nube puede no tener salida a internet).
- No escribas nombres de personas que no sean los artistas, ni para quién se hace el calendario.
- **Solo puedes cambiar** `data.js`, `tools/update/artists.json` y `tools/update/dismissed.json`.
  La integración automática rechaza cualquier otro fichero.
- Los `id` de los conciertos ya publicados no se cambian nunca (son enlaces y ficheros `.ics`).
- Las bandas tributo a artistas que no son rioplatenses (p. ej. Oeisis, tributo argentino a Oasis) no se incluyen.

## Pasos

Hoy = `TZ=Europe/Madrid date +%F`. Periodo = de hoy a hoy + 365 días.

1. **Lee** `data.js`, `lib.js` (`GENRES`, `COUNTRIES`), `tools/update/artists.json`,
   `tools/update/news.json` (pistas de noticias y agendas municipales que recoge la tarea
   «Noticias» cada 3 horas) y `tools/update/dismissed.json` (pistas ya revisadas).

2. **Quita los conciertos pasados** (fecha anterior a hoy).

3. **Revisa cada concierto publicado** en su fuente oficial:
   - cancelado → `"status": "cancelado"`; aplazado sin fecha nueva → `"status": "aplazado"`;
   - aplazado con fecha nueva → cambia `date` (y `time`), conserva el `id` y explica el cambio en `note`;
   - completa o corrige `time`, `price` ("desde 39,70 €", "Gratis"…), `venue` y `tour` si han cambiado;
   - si la fuente no responde, déjalo como está.

4. **Busca conciertos nuevos** en España en el periodo. Prioriza, sin pasar de unas 80 búsquedas:
   - las pistas de `news.json` (de una en una);
   - agendas que ya recogen giras de artistas argentinos por España: https://argentinosporespana.es/agenda
     (pista; la fuente oficial suele ser la ticketera que enlaza, p. ej. conciertosya.com);
   - los artistas de `artists.json`, con búsquedas como «<artista> gira España 2027» o «<artista>
     concierto Madrid» (agrupa varios artistas por búsqueda cuando puedas);
   - búsquedas generales: «gira España 2027 rock argentino», «músico uruguayo concierto España»,
     «cantante argentina gira española», «tango concierto Madrid», «cuarteto cordobés España»…;
   - carteles de festivales españoles (Mad Cool, Primavera Sound, Sónar, BBK Live, Viña Rock,
     Cruïlla, Low, Arenal Sound, Sonorama, Starlite, Noches del Botánico, Jardins de Pedralbes,
     Cala Mijas, Tomavistas…) por si incluyen artistas argentinos o uruguayos.

   Cada fecha en una ciudad es un concierto (una gira de 6 fechas son 6 entradas). Comprueba que no
   esté ya publicado (mismo artista y fecha). Formato:
   - `id`: `<artista>-<ciudad>-<AAAAMMDD>` en minúsculas sin tildes, con guiones
     (p. ej. `dante-spinetta-madrid-20270312`);
   - `country`: "AR", "UY" o combinados ("AR/MX"); `genre`: uno de `GENRES`;
   - `source`: dominios de las fuentes separados por " · ";
   - `refs` solo para agendas municipales: "mad:<id>" (Madrid) o "bcn:<id>" (Barcelona).

5. **Artistas nuevos**: si encuentras un artista argentino o uruguayo que no está en
   `artists.json`, añádelo a `artists` (`name`, `country`, `genre`; `aliases`, `ambiguous`,
   `commonWord` si hace falta). Si revisas uno que resulta no serlo, añádelo a `exclude` con
   `reason` y la fecha.

6. **Pistas revisadas**: por cada enlace de `news.json` que hayas resuelto (añadido a `data.js` o
   descartado porque no es rioplatense, no es en España o no es un concierto), añade a
   `tools/update/dismissed.json` la entrada `"<enlace>": "<hoy>"`. Las que aún no tengan fechas
   confirmadas déjalas sin marcar: se revisarán la semana que viene.

7. **Escribe `data.js` siempre con el ayudante**, que conserva el formato (JSON estricto, un
   concierto por línea, ordenados):

   ```sh
   python3 - <<'PY'
   import sys, datetime as dt
   sys.path.insert(0, 'tools/update')
   import update as u
   concerts, consts = u.read_data()
   # … modificar la lista concerts (diccionarios) …
   today = dt.date.today().isoformat()   # o la fecha de España
   consts.update(WINDOW_START=today, WINDOW_END=u.add_days(today, 365), UPDATED=today)
   u.write_data(concerts, consts)
   PY
   ```

   Actualiza siempre `WINDOW_START`, `WINDOW_END` y `UPDATED`, aunque no haya más cambios: así la
   web deja de avisar de que la lista es antigua.

8. **Valida**: `./tools/test.sh`. Tiene que terminar con «prueba de humo OK»; corrige lo que falle.
   (Usa `node`; los avisos sobre enlaces `http` de fuentes oficiales son aceptables.)

9. **Sube** a una rama nueva `claude/actualizacion-<hoy>` (nunca directamente a `main`):

   ```sh
   git checkout -b claude/actualizacion-$(TZ=Europe/Madrid date +%F)
   git add data.js tools/update/artists.json tools/update/dismissed.json
   git commit -F mensaje.txt     # mensaje.txt fuera del repositorio, p. ej. en /tmp
   git push -u origin HEAD
   ```

   Mensaje del commit: «Actualización semanal <hoy>», línea en blanco y un resumen con secciones
   *Añadidos*, *Cambios*, *Quitados*, *Artistas nuevos*, *Pistas descartadas* y *Pendientes*
   (pistas sin confirmar), con fuente de cada cosa. Si `git` no tiene identidad configurada, usa
   `git -c user.name="Claude" -c user.email="noreply@anthropic.com" commit …`.

   El flujo de GitHub «Integrar actualización» la valida de nuevo, la pasa a `main`, publica la web
   y borra la rama.

10. **Termina** con el mismo resumen del commit.
