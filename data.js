// Datos de Rock Rioplatense: conciertos de artistas argentinos y uruguayos en España.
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

const concerts = [
  {"id": "cazzu-barcelona-20261129", "artist": "Cazzu", "country": "AR", "genre": "urbano", "date": "2026-11-29", "time": "20:00", "city": "Barcelona", "venue": "Sala Razzmatazz 1", "price": "desde 39,70 €", "url": "https://www.laganzua.net/conciertos/cazzu-barcelona-1015209", "source": "laganzua.net"},
  {"id": "cadillacs-madrid-20261129", "artist": "Los Fabulosos Cadillacs", "country": "AR", "genre": "rock", "date": "2026-11-29", "time": "20:30", "city": "Madrid", "venue": "Live Las Ventas", "price": "desde 53,70 €", "tour": "Tour Europa 2026", "url": "https://www.laganzua.net/conciertos/los-fabulosos-cadillacs-madrid-1016117", "source": "laganzua.net"},
  {"id": "saramalacara-madrid-20261129", "artist": "Saramalacara", "country": "AR", "genre": "urbano", "date": "2026-11-29", "time": "20:30", "city": "Madrid", "venue": "Sala La Riviera", "price": "desde 27,60 €", "note": "Hyperpop y emo trap; forma parte del colectivo argentino Rip Gang.", "url": "https://www.laganzua.net/conciertos/saramalacara-madrid-1016838", "source": "laganzua.net"},
  {"id": "cazzu-barcelona-20261130", "artist": "Cazzu", "country": "AR", "genre": "urbano", "date": "2026-11-30", "time": "20:00", "city": "Barcelona", "venue": "Sala Razzmatazz 1", "price": "desde 39,70 €", "note": "Segunda fecha en Barcelona.", "url": "https://www.laganzua.net/conciertos/cazzu-segunda-fecha-barcelona-barcelona-1015282", "source": "laganzua.net"},
  {"id": "catupecu-palma-20261201", "artist": "Catupecu Machu", "country": "AR", "genre": "rock", "date": "2026-12-01", "time": "21:00", "city": "Palma", "region": "Mallorca", "venue": "Sala Es Gremi (Son Castelló)", "price": "desde 38,99 €", "url": "https://www.laganzua.net/conciertos/catupecu-machu-son-castello-1016857", "source": "laganzua.net"},
  {"id": "catupecu-alicante-20261202", "artist": "Catupecu Machu", "country": "AR", "genre": "rock", "date": "2026-12-02", "time": "21:00", "city": "Alicante", "venue": "Sala Marearock", "price": "desde 38,99 €", "url": "https://www.laganzua.net/conciertos/catupecu-machu-alicante-1016858", "source": "laganzua.net"},
  {"id": "catupecu-valencia-20261204", "artist": "Catupecu Machu", "country": "AR", "genre": "rock", "date": "2026-12-04", "time": "21:30", "city": "Valencia", "venue": "Sala Rock City", "price": "desde 38,99 €", "url": "https://www.laganzua.net/conciertos/catupecu-machu-valencia-1016859", "source": "laganzua.net"},
  {"id": "catupecu-malaga-20261205", "artist": "Catupecu Machu", "country": "AR", "genre": "rock", "date": "2026-12-05", "time": "21:00", "city": "Málaga", "venue": "Sala La Trinchera", "price": "desde 38,99 €", "url": "https://www.laganzua.net/conciertos/catupecu-machu-malaga-1016860", "source": "laganzua.net"},
  {"id": "tini-valencia-20270119", "artist": "Tini", "country": "AR", "genre": "pop", "date": "2027-01-19", "time": "20:00", "city": "Valencia", "venue": "Roig Arena", "price": "desde 69 € (VIP desde 212,70 €)", "tour": "FUTTTURA TOUR", "url": "https://www.laganzua.net/conciertos/tini-valencia-1015287", "source": "laganzua.net · eldebate.com"},
  {"id": "tini-valencia-20270120", "artist": "Tini", "country": "AR", "genre": "pop", "date": "2027-01-20", "time": "20:00", "city": "Valencia", "venue": "Roig Arena", "price": "desde 69 € (VIP desde 212,70 €)", "tour": "FUTTTURA TOUR", "note": "Segunda fecha en Valencia.", "url": "https://www.laganzua.net/conciertos/tini-segunda-fecha-valencia-valencia-1015288", "source": "laganzua.net · eldebate.com"},
  {"id": "tini-barcelona-20270122", "artist": "Tini", "country": "AR", "genre": "pop", "date": "2027-01-22", "time": "20:00", "city": "Barcelona", "venue": "Palau Sant Jordi", "price": "desde 86 € (VIP desde 212 €)", "tour": "FUTTTURA TOUR", "url": "https://www.laganzua.net/conciertos/tini-barcelona-1015285", "source": "laganzua.net"},
  {"id": "tini-barcelona-20270123", "artist": "Tini", "country": "AR", "genre": "pop", "date": "2027-01-23", "time": "20:00", "city": "Barcelona", "venue": "Palau Sant Jordi", "price": "desde 69 € (VIP desde 212 €)", "tour": "FUTTTURA TOUR", "note": "Segunda fecha en Barcelona.", "url": "https://www.laganzua.net/conciertos/tini-segunda-fecha-barcelona-barcelona-1015286", "source": "laganzua.net"},
  {"id": "tini-madrid-20270126", "artist": "Tini", "country": "AR", "genre": "pop", "date": "2027-01-26", "time": "20:00", "city": "Madrid", "venue": "Movistar Arena", "price": "desde 69 € (VIP desde 212 €)", "tour": "FUTTTURA TOUR", "url": "https://www.laganzua.net/conciertos/tini-madrid-1015283", "source": "laganzua.net · esmadrid.com"},
  {"id": "tini-madrid-20270127", "artist": "Tini", "country": "AR", "genre": "pop", "date": "2027-01-27", "time": "20:00", "city": "Madrid", "venue": "Movistar Arena", "price": "desde 69 € (VIP desde 212 €)", "tour": "FUTTTURA TOUR", "note": "Segunda fecha en Madrid. Algún listado (esmadrid.com) menciona también el 28 de enero; no confirmado en la ficha de venta.", "url": "https://www.laganzua.net/conciertos/tini-segunda-fecha-madrid-madrid-1015284", "source": "laganzua.net · esmadrid.com"},
  {"id": "londra-madrid-20270321", "artist": "Paulo Londra", "country": "AR", "genre": "urbano", "date": "2027-03-21", "time": "20:30", "city": "Madrid", "venue": "Movistar Arena", "price": "desde 45,50 €", "tour": "Gira de \"entre CIELOS\"", "url": "https://www.laganzua.net/conciertos/paulo-londra-madrid-1018338", "source": "laganzua.net"},
  {"id": "londra-valencia-20270325", "artist": "Paulo Londra", "country": "AR", "genre": "urbano", "date": "2027-03-25", "time": "21:00", "city": "Valencia", "venue": "Roig Arena", "tour": "Gira de \"entre CIELOS\"", "url": "https://www.laganzua.net/conciertos/paulo-londra-valencia-1018339", "source": "laganzua.net"},
  {"id": "spinetta-malaga-20270408", "artist": "Dante Spinetta", "country": "AR", "genre": "urbano", "date": "2027-04-08", "time": "21:00", "city": "Málaga", "venue": "Sala La Trinchera", "price": "desde 33 €", "tour": "Presenta \"Día 3\"", "url": "https://www.laganzua.net/conciertos/dante-spinetta-malaga-1018050", "source": "laganzua.net"},
  {"id": "spinetta-madrid-20270409", "artist": "Dante Spinetta", "country": "AR", "genre": "urbano", "date": "2027-04-09", "time": "21:00", "city": "Madrid", "venue": "Sala Villanos", "price": "desde 33 €", "tour": "Presenta \"Día 3\"", "url": "https://www.laganzua.net/conciertos/dante-spinetta-madrid-1018051", "source": "laganzua.net"},
  {"id": "spinetta-barcelona-20270410", "artist": "Dante Spinetta", "country": "AR", "genre": "urbano", "date": "2027-04-10", "time": "21:00", "city": "Barcelona", "venue": "Sala Razzmatazz 2", "price": "desde 33 €", "tour": "Presenta \"Día 3\"", "url": "https://www.laganzua.net/conciertos/dante-spinetta-barcelona-1018052", "source": "laganzua.net"},
  {"id": "spinetta-alicante-20270411", "artist": "Dante Spinetta", "country": "AR", "genre": "urbano", "date": "2027-04-11", "time": "21:00", "city": "Alicante", "venue": "Sala Stereo", "price": "desde 33 €", "tour": "Presenta \"Día 3\"", "url": "https://www.laganzua.net/conciertos/dante-spinetta-alicante-1018053", "source": "laganzua.net"},
  {"id": "baldomir-barcelona-20270417", "artist": "Felipe Baldomir", "country": "UY", "genre": "folk", "date": "2027-04-17", "time": "20:00", "city": "Barcelona", "venue": "Sala Wolf", "price": "desde 27,50 €", "note": "Cantautor uruguayo de indie folk afincado en Australia.", "url": "https://www.laganzua.net/conciertos/felipe-baldomir-barcelona-1018178", "source": "laganzua.net"},
  {"id": "sinbandera-madrid-20270509", "artist": "Sin Bandera", "country": "AR/MX", "genre": "pop", "date": "2027-05-09", "time": "20:30", "city": "Madrid", "venue": "Movistar Arena", "price": "desde 49,50 €", "note": "Dúo del argentino Noel Schajris y el mexicano Leonel García.", "url": "https://www.laganzua.net/conciertos/sin-bandera-madrid-1018340", "source": "laganzua.net"}
];

// ── Periodo cubierto (lo actualiza la tarea semanal) ──
const WINDOW_START = '2026-11-29';   // primer día del periodo cubierto
const WINDOW_END   = '2027-11-29';   // último día (12 meses)
const UPDATED      = '2026-11-29';   // fecha de la última revisión de fuentes
const STALE_AFTER_DAYS = 14;         // a partir de cuántos días se avisa de que los datos son antiguos
