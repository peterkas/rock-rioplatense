// Genera ics/<id>.ics (uno por concierto) a partir de data.js + lib.js.
// Se ejecuta con jsc (Mac) o Node (GitHub) desde tools/build-ics.sh, que reparte la salida.
// Formato de salida: para cada fichero, una línea "=====FILE <ruta>" y su contenido.

function esc(s){
  return String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n');
}
function utf8len(ch){
  const c = ch.codePointAt(0);
  return c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
}
// RFC 5545: líneas de máximo 75 octetos; las de continuación empiezan por un espacio.
function fold(line){
  const out = [];
  let cur = '', bytes = 0;
  for (const ch of line) {
    const b = utf8len(ch);
    if (bytes + b > 75) { out.push(cur); cur = ' '; bytes = 1; }
    cur += ch; bytes += b;
  }
  out.push(cur);
  return out;
}

function calendarFor(c){
  const t = (hhmm) => hhmm.replace(':', '') + '00';
  const timing = c.time
    // Hora local "flotante": se interpreta en la zona horaria del dispositivo (España).
    ? [`DTSTART:${compact(c.date)}T${t(c.time)}`, `DTEND:${compact(c.date)}T${t(addMinutes(c.time, CONCERT_DURATION_MIN))}`]
    : [`DTSTART;VALUE=DATE:${compact(c.date)}`, `DTEND;VALUE=DATE:${compact(addDays(c.date, 1))}`];
  const desc = [
    c.tour,
    c.price ? `Entradas ${c.price}` : '',
    c.note,
    `Entradas e info: ${c.url}`,
    `Más: ${SITE_URL}#c-${c.id}`,
  ].filter(Boolean).join('\n\n');
  const lines = [
    'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Rock Rioplatense//ES', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH',
    `X-WR-CALNAME:${esc(c.artist)}`,
    'BEGIN:VEVENT',
    `UID:${c.id}@rock-rioplatense`,
    `DTSTAMP:${compact(UPDATED)}T000000Z`,
    `SUMMARY:${esc(`${c.artist} en concierto`)}`,
    `LOCATION:${esc(`${c.venue}, ${c.city}`)}`,
    ...timing,
    `DESCRIPTION:${esc(desc)}`,
    `URL:${SITE_URL}#c-${c.id}`,
    // Avisos: el día anterior a las 12:00 y 3 horas antes del concierto
    'BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${esc(`Mañana: ${c.artist}`)}`,
    `TRIGGER:${c.time ? '-PT' + (Number(c.time.split(':')[0]) + 12) + 'H' + Number(c.time.split(':')[1]) + 'M' : '-PT12H'}`, 'END:VALARM',
    ...(c.time ? ['BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${esc(`${c.artist} a las ${c.time}`)}`, 'TRIGGER:-PT3H', 'END:VALARM'] : []),
    'END:VEVENT',
    'END:VCALENDAR',
  ];
  return lines.flatMap(fold).join('\r\n') + '\r\n';
}

concerts.forEach(c => {
  print(`=====FILE ics/${c.id}.ics`);
  print(calendarFor(c));
});
