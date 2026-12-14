// Utilidades compartidas por la página (index.html) y el generador de .ics (tools/ics.js).
// Sin acceso al DOM: fechas, etiquetas y textos derivados de data.js.

const MONTHS_ES = ['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic'];
const MONTHS_LONG = ['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'];
const WD_SHORT = ['lun','mar','mié','jue','vie','sáb','dom'];
const WD_LONG = ['lunes','martes','miércoles','jueves','viernes','sábado','domingo'];
const SITE_URL = 'https://peterkas.github.io/rock-rioplatense/';
const CONCERT_DURATION_MIN = 150; // duración supuesta para el calendario (2 h 30 min)

const GENRES = {
  rock:    'Rock',
  urbano:  'Urbano',
  pop:     'Pop',
  folk:    'Folk y autor',
  cumbia:  'Cumbia y cuarteto',
  tango:   'Tango',
  reggae:  'Reggae',
  tributo: 'Tributo'
};
const COUNTRIES = {
  AR: { flag:'🇦🇷', name:'Argentina' },
  UY: { flag:'🇺🇾', name:'Uruguay' },
  MX: { flag:'🇲🇽', name:'México' },
  CL: { flag:'🇨🇱', name:'Chile' },
  ES: { flag:'🇪🇸', name:'España' }
};
function countryCodes(c){ return String(c.country || '').split('/').filter(Boolean); }
function flags(c){ return countryCodes(c).map(k => (COUNTRIES[k] || {}).flag || k).join(''); }
function mainCountry(c){ return countryCodes(c)[0] || ''; }

function iso(y,m,d){ return `${y}-${String(m+1).padStart(2,'0')}-${String(d).padStart(2,'0')}`; }
function parseISO(s){ const [y,m,d] = s.split('-').map(Number); return {y, m:m-1, d}; }
function compact(s){ return s.replace(/-/g,''); }
function addDays(s, n){
  const {y,m,d} = parseISO(s);
  const t = new Date(Date.UTC(y,m,d) + n*86400000);
  return iso(t.getUTCFullYear(), t.getUTCMonth(), t.getUTCDate());
}
function daysBetween(a, b){
  const A = parseISO(a), B = parseISO(b);
  return Math.round((Date.UTC(B.y,B.m,B.d) - Date.UTC(A.y,A.m,A.d)) / 86400000);
}
function weekdayIdx(s){ const {y,m,d} = parseISO(s); return (new Date(Date.UTC(y,m,d)).getUTCDay() + 6) % 7; } // 0=lun … 6=dom
function fmtDayMonth(s){ const {m,d} = parseISO(s); return `${d} de ${MONTHS_LONG[m]}`; }
function fmtFull(s){ return `${fmtDayMonth(s)} de ${parseISO(s).y}`; }
function fmtShort(s){ const {m,d} = parseISO(s); return `${WD_SHORT[weekdayIdx(s)]} ${d} ${MONTHS_ES[m]}`; }
function fmtLong(s){ const {m,d,y} = parseISO(s); return `${WD_LONG[weekdayIdx(s)]} ${d} de ${MONTHS_LONG[m]} de ${y}`; }

function addMinutes(time, mins){
  const [h, m] = time.split(':').map(Number);
  const t = Math.min(h*60 + m + mins, 23*60 + 59);
  return `${String(Math.floor(t/60)).padStart(2,'0')}:${String(t%60).padStart(2,'0')}`;
}
function placeText(c){ return `${c.venue} · ${c.city}${c.region ? ` (${c.region})` : ''}`; }
