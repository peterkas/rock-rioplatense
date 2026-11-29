// Resumen de lo que pintaría la página (se ejecuta después del script de index.html).
(function(){
  const fails = [];
  const upcoming = concerts.filter(c => c.date >= TODAY);
  const cardsShown = ids.months.children.reduce((n, b) => n + b.children[1].children.length, 0);
  if (!isFiltered() && cardsShown !== upcoming.length) fails.push(`lista: ${cardsShown} tarjetas, esperadas ${upcoming.length}`);
  ids.months.children.forEach(b => b.children[1].children.forEach(c => { if (!c.id || !c.id.startsWith('c-')) fails.push('tarjeta sin ancla'); }));

  print(`hoy       : ${TODAY}`);
  print(`cabecera  : ${ids.range.textContent} · ${ids.updatedLine.textContent}`);
  print(`aviso     : ${ids.staleNotice.hidden ? '(ninguno)' : ids.staleNotice.innerHTML.replace(/<[^>]+>/g, '')}`);
  print(`resumen   : ${ids.countNote.textContent}`);
  print(`30 días   : ${ids.soonList.children.length} conciertos${ids.soonEmpty.hidden ? '' : ' · ' + ids.soonEmpty.textContent}`);
  ids.soonList.children.forEach(a => { const m = a.innerHTML.replace(/\s+/g, ' ').match(/soon-when">(.*?)<\/div>.*soon-title">(.*?)</); if (m) print(`   ▸ ${m[1].replace(/<br>/g, ' ').padEnd(12)} ${m[2]}`); });
  ids.months.children.forEach(b => print(`mes       : ${b.children[0].innerHTML.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim()}`));
  print(`celebrados: ${ids.pastCards.children.length}`);
  if (fails.length) { fails.forEach(f => print(`FALLO: ${f}`)); throw new Error('prueba de humo fallida'); }
  print('prueba de humo OK');
})();
