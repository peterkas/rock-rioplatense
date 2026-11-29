#!/bin/sh
# Mantiene la incidencia «Revisar artistas detectados» (etiqueta "revisar") a partir del texto que
# genera update.py --issue. Uso (en GitHub Actions, con GH_TOKEN): tools/update/issue.sh <fichero>
#  - fichero con contenido y sin incidencia abierta → la crea (GitHub avisa por email / app);
#  - con contenido y abierta → la actualiza y comenta solo si el texto ha cambiado;
#  - fichero vacío y abierta → la cierra.
set -eu
BODY="$1"
gh label create revisar --color FCD116 --description "Artistas y noticias detectados que necesitan revisión" --force >/dev/null
OPEN=$(gh issue list --label revisar --state open --json number -q '.[].number' | head -n 1)
if [ -s "$BODY" ]; then
  if [ -z "$OPEN" ]; then
    gh issue create --label revisar --title "Revisar artistas detectados" --body-file "$BODY"
  else
    CUR=$(gh issue view "$OPEN" --json body -q .body)
    NEW=$(cat "$BODY")
    if [ "$CUR" != "$NEW" ]; then
      gh issue edit "$OPEN" --body-file "$BODY" >/dev/null
      gh issue comment "$OPEN" --body "Hay novedades para revisar ($(TZ=Europe/Madrid date '+%F %H:%M'))." >/dev/null
      echo "Incidencia #$OPEN actualizada"
    else
      echo "Incidencia #$OPEN sin cambios"
    fi
  fi
elif [ -n "$OPEN" ]; then
  gh issue close "$OPEN" --comment "Nada pendiente de revisar. ✅"
fi
