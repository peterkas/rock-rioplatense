// Valida data.js. Se ejecuta tras data.js y lib.js:
//   jsc data.js lib.js tools/check.js                       (Mac)
//   node tools/node-run.js data.js lib.js tools/check.js    (GitHub Actions)
// Si hay errores, lanza una excepción (código de salida ≠ 0) y no se publica nada.
(function(){
  const errors = [], warnings = [];
  const err = (m) => errors.push(m), warn = (m) => warnings.push(m);
  const isDate = (s) => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s)
    && iso(parseISO(s).y, parseISO(s).m, parseISO(s).d) === s;

  [['WINDOW_START', WINDOW_START], ['WINDOW_END', WINDOW_END], ['UPDATED', UPDATED]]
    .forEach(([n, v]) => { if (!isDate(v)) err(`${n} no es una fecha válida: ${v}`); });
  if (WINDOW_START > WINDOW_END) err('WINDOW_START es posterior a WINDOW_END');

  const ids = new Set();
  concerts.forEach((c, i) => {
    const where = `concierto #${i + 1} (${c.id || 'sin id'})`;
    if (!/^[a-z0-9-]+$/.test(c.id || '')) err(`${where}: id no válido (solo a-z, 0-9 y guiones)`);
    if (ids.has(c.id)) err(`${where}: id repetido`);
    ids.add(c.id);
    ['artist', 'city', 'venue', 'source'].forEach(k => {
      if (typeof c[k] !== 'string' || !c[k].trim()) err(`${where}: falta "${k}"`);
    });
    if (!(c.genre in GENRES)) err(`${where}: genre debe ser ${Object.keys(GENRES).join(' | ')}`);
    const cc = countryCodes(c);
    if (!cc.length || cc.some(k => !(k in COUNTRIES))) err(`${where}: country no válido (${c.country})`);
    if (!cc.some(k => k === 'AR' || k === 'UY')) warn(`${where}: ningún país es AR ni UY`);
    if (!isDate(c.date)) err(`${where}: date no es una fecha válida`);
    else {
      if (c.date < WINDOW_START) warn(`${where}: es anterior al periodo cubierto; se puede quitar`);
      if (c.date > WINDOW_END) warn(`${where}: es posterior al periodo cubierto`);
    }
    if (c.time !== undefined && !/^([01]?\d|2[0-3]):[0-5]\d$/.test(c.time)) err(`${where}: time debe ser HH:MM`);
    if (!/^https?:\/\/\S+$/.test(c.url || '')) err(`${where}: url debe ser una URL http(s)`);
    else if (c.url.startsWith('http:')) warn(`${where}: url sin https (aceptado solo si la fuente oficial no lo ofrece)`);
    if (c.status !== undefined && !['cancelado', 'aplazado'].includes(c.status)) err(`${where}: status debe ser cancelado | aplazado`);
    if (c.refs !== undefined && (!Array.isArray(c.refs) || c.refs.some(r => typeof r !== 'string' || !/^[a-z]+:\S+$/.test(r)))) err(`${where}: refs debe ser una lista de "fuente:id"`);
    ['price', 'tour', 'note', 'region'].forEach(k => {
      if (c[k] !== undefined && (typeof c[k] !== 'string' || !c[k].trim())) err(`${where}: ${k} debe ser texto`);
    });
  });

  warnings.forEach(w => print(`aviso: ${w}`));
  if (errors.length) {
    errors.forEach(e => print(`ERROR: ${e}`));
    throw new Error(`data.js tiene ${errors.length} error(es)`);
  }
  const artists = new Set(concerts.map(c => c.artist)).size;
  print(`data.js OK: ${concerts.length} conciertos de ${artists} artistas${warnings.length ? `, ${warnings.length} aviso(s)` : ''}`);
})();
