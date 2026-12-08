/* Anrufe: gemeinsame Logik fuer Handy und Mac. Zustand kommt vom Server (/api/zustand),
   Aenderungen per Server-Sent Events (/api/ereignisse), Aktionen per POST /api/<aktion>.
   Grundsatz der Oberflaeche: je Schritt ein gefuellter Knopf, alles Weitere erst auf Klick. */
const MODE = document.body.dataset.mode;
let Z = null, gez = { phase: null, id: null, v: -1 };
const $ = s => document.querySelector(s);
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const idq = s => esc(s).replace(/'/g, "\\'");
const ERG = { interesse: 'Interesse', nein: 'Nein', nicht_erreicht: 'Nicht erreicht', spaeter: 'Später' };

async function lade() { try { const r = await fetch('/api/zustand', { cache: 'no-store' }); Z = await r.json(); render(); } catch (e) { } }
function sse() { const es = new EventSource('/api/ereignisse'); es.onmessage = () => lade(); es.onerror = () => { es.close(); setTimeout(sse, 2000); }; }
async function post(p, b) { try { await fetch('/api/' + p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b || {}) }); } catch (e) { } await lade(); }
document.addEventListener('visibilitychange', () => { if (!document.hidden) lade(); });
setInterval(() => { if (!document.hidden) lade(); }, 3000);
setInterval(() => { const t = $('#timer'); if (t && Z && Z.anruf) t.textContent = dauer(Z.anruf.zeit_start); }, 1000);

function startAnruf(id) {
  const b = JSON.stringify({ id: id, modus: Z.modus });
  try { navigator.sendBeacon('/api/start', new Blob([b], { type: 'application/json' })); } catch (e) { fetch('/api/start', { method: 'POST', body: b }); }
  setTimeout(lade, 700);
  return true;
}
function dauer(iso) { if (!iso) return ''; const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000)); return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); }
function datumLang() { return new Date().toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' }); }
function zeitKurz(z) { return z ? z.slice(8, 10) + '.' + z.slice(5, 7) + '. ' + z.slice(11, 16) : ''; }  // "2026-12-07 10:12" -> "07.12. 10:12"
function offeneLeads() { const L = Z.liste || {}; return [].concat(L.wiedervorlage || [], L.nochmal || [], L.neu || []); }
function heuteSatz() {
  const e = (Z.liste && Z.liste.erledigt) || [];
  if (!e.length) return 'Heute noch kein Anruf';
  const erreicht = e.filter(l => l.letzter && l.letzter.ergebnis !== 'nicht_erreicht').length;
  const interesse = e.filter(l => l.letzter && l.letzter.ergebnis === 'interesse').length;
  return 'Heute ' + e.length + (e.length === 1 ? ' Anruf, ' : ' Anrufe, ') + erreicht + ' erreicht, ' + interesse + ' mit Interesse';
}

/* ---------- Bausteine ---------- */
function leadMeta(l) { return [l.branche, l.ort].filter(Boolean).map(esc).join(' · '); }
function ergMarke(e) { return '<span class="erg ' + esc(e || '') + '"></span>' + esc(ERG[e] || e || ''); }
function anlass(l) { return l.grund && l.grund !== 'Neu' ? '<span class="marker">' + esc(l.grund) + '</span>' : ''; }
function zuletzt(l) { return l.letzter ? 'Zuletzt ' + zeitKurz(l.letzter.zeit) + ': ' + esc(ERG[l.letzter.ergebnis] || l.letzter.ergebnis) + (l.letzter.diktat ? ' · „' + esc(l.letzter.diktat) + '“' : '') : ''; }
/* Aufklapper, der sein Auf/Zu ueber das Neuzeichnen hinweg behaelt */
const auf = {};
function det(id, titel, inhalt) {
  return '<details id="' + id + '"' + (auf[id] ? ' open' : '') + ' ontoggle="auf[this.id]=this.open"><summary>' + titel + '</summary>' + inhalt + '</details>';
}
function ergebnisRaster() {
  return '<div class="ausgang">' + [['interesse', 'will mehr wissen'], ['spaeter', 'nochmal anrufen'], ['nein', 'kein Bedarf'], ['nicht_erreicht', 'keiner dran']].map(([k, t]) =>
    '<button class="btn" onclick="post(\'ergebnis\',{ergebnis:\'' + k + '\'})"><span class="erg ' + k + '"></span>' + ERG[k] + '<small>' + t + '</small></button>').join('') + '</div>';
}
function waVorlage(n) {
  const v = Z.texte.whatsapp_vorlage || ''; if (!v) return '';
  const p = (n.von || '').split(',')[0].trim();
  const gruss = /^(Frau|Herr) /.test(p) ? 'Guten Tag ' + p : 'Guten Tag';
  return v.replace('{gruss}', gruss);
}
function nachfassenKarte(n) {
  const vorlage = !n.entwurf && !n.laeuft;
  const text = n.entwurf || (vorlage ? waVorlage(n) : '');
  const wa = 'https://wa.me/' + n.nummer.replace(/\D/g, '') + (text ? '?text=' + encodeURIComponent(text) : '');
  let s = '<div class="nf"><div class="zn">WhatsApp an ' + esc(n.name) + '</div><div class="mut klein">' + esc(n.von) + ' · ' + esc(n.nummer) + '</div>';
  if (text) s += det('nf-' + n.anruf_id, 'Text ansehen', '<div class="wa-text">' + esc(text) + '</div>' + (vorlage ? '<p class="mut klein">' + esc(Z.texte.whatsapp_vorlage_hinweis || 'Vorlage') + '</p>' : ''));
  else s += '<p class="mut klein">' + (n.laeuft ? 'Der Text wird gerade geschrieben …' : 'Kein Entwurf. Text selbst schreiben.') + '</p>';
  return s + '<div class="paar"><a class="btn haupt" href="' + wa + '">WhatsApp öffnen</a><button class="btn" onclick="post(\'whatsapp_gesendet\',{anruf_id:\'' + n.anruf_id + '\'})">Ist gesendet</button></div></div>';
}
function erledigtZeilen() {
  const e = (Z.liste && Z.liste.erledigt) || [];
  return e.map(l => '<div class="z"><span class="nr">' + esc(l.letzter ? l.letzter.zeit.slice(11) : '') + '</span><div class="zm"><div class="zn">' + esc(l.name) + '</div><div class="mut klein">' + ergMarke((l.letzter || {}).ergebnis) + (l.letzter && l.letzter.diktat ? ' · ' + esc(l.letzter.diktat) : '') + '</div></div></div>').join('');
}

/* ---------- Handy ---------- */
function hListe() {
  const L = Z.liste || {}, nf = L.nachfassen || [], alle = offeneLeads(), erl = L.erledigt || []; let s = '';
  if (Z.meldung) s += '<p class="meld">' + esc(Z.meldung) + '</p>';
  s += '<p class="mut klein">' + heuteSatz() + '</p>';
  if (!erl.length && Z.texte.zeiten_hinweis) s += '<p class="mut klein">' + esc(Z.texte.zeiten_hinweis) + '</p>';
  if (nf.length) s += '<h2>Noch zu schicken</h2>' + nf.map(nachfassenKarte).join('');
  if (!alle.length) s += '<p class="leer">Die Liste ist für heute leer.</p>';
  else {
    const l = alle[0], n = [anlass(l), esc(l.notiz), zuletzt(l)].filter(Boolean);
    s += '<h2>Als Nächstes</h2><div class="name">' + esc(l.name) + '</div><div class="mut">' + leadMeta(l) + '</div>' + (n.length ? '<div class="klein notizen">' + n.join('<br>') + '</div>' : '');
    /* Liegt noch eine WhatsApp offen, ist die zuerst dran: dann ist der Anruf-Knopf nur Umriss */
    s += '<a class="btn ' + (nf.length ? '' : 'haupt ') + 'voll tel" href="tel:' + esc(l.tel) + '" onclick="return startAnruf(\'' + idq(l.id) + '\')">Anrufen ' + esc(l.tel_anzeige) + '</a>';
    s += '<div class="neben"><button class="leise" onclick="post(\'ueberspringen\',{id:\'' + idq(l.id) + '\'})">Heute überspringen</button></div>';
    s += '<div class="chips modus"><span class="chip' + (Z.modus === 'diktat' ? ' an' : '') + '" onclick="post(\'modus\',{modus:\'diktat\'})">Diktat danach</span><span class="chip' + (Z.modus === 'ansage' ? ' an' : '') + '" onclick="post(\'modus\',{modus:\'ansage\'})">Mit Ansage aufnehmen</span></div>';
    if (Z.modus === 'ansage') s += '<p class="mut klein">' + esc(Z.texte.ansage_hinweis || '') + '</p>';
    if (alle.length > 1) s += '<h2>Danach</h2>' + alle.slice(1).map((x, i) => '<div class="z"><span class="nr">' + (i + 2) + '</span><div class="zm"><div class="zn">' + esc(x.name) + '</div><div class="mut klein">' + esc(x.ort || x.branche) + (anlass(x) ? ' · ' + anlass(x) : '') + '</div></div><a class="tel-nr" href="tel:' + esc(x.tel) + '" onclick="return startAnruf(\'' + idq(x.id) + '\')">' + esc(x.tel_anzeige) + '</a></div>').join('');
  }
  if (L.uebersprungen) s += '<p class="mut klein" style="margin-top:14px">' + L.uebersprungen + ' heute übersprungen · <a href="#" onclick="post(\'ueberspringen_zurueck\');return false">zurückholen</a></p>';
  if (erl.length) s += det('erledigt', 'Heute erledigt (' + erl.length + ')', erledigtZeilen());
  return s;
}
function hKopf(l) {
  const n = [esc(l.notiz), l.ansprechpartner ? 'Ansprechpartner: ' + esc(l.ansprechpartner) : '', zuletzt(l)].filter(Boolean);
  return '<div class="name">' + esc(l.name) + '</div><div class="mut">' + leadMeta(l) + '</div>' + (n.length ? '<div class="klein notizen">' + n.join('<br>') + '</div>' : '');
}
function hAnruf() {
  const l = Z.aktiv, a = Z.anruf;
  let s = '<h2>' + (a && a.einwilligung_aufnahme ? '<span class="punkt"></span> Aufnahme läuft' : 'Im Gespräch') + ' · <span id="timer">' + dauer(a && a.zeit_start) + '</span></h2>' + hKopf(l);
  s += '<h2>Wie ist es ausgegangen?</h2>' + ergebnisRaster();
  s += '<h2>Einwand gehört?</h2><div class="chips">' + (Z.karten || []).map(k => '<span class="chip' + (a && a.einwaende.includes(k.id) ? ' an' : '') + '" onclick="this.classList.toggle(\'an\');post(\'einwand\',{karte:\'' + k.id + '\'})">' + esc(k.titel) + '</span>').join('') + '</div>';
  return s + '<div class="neben"><button class="leise" onclick="if(confirm(\'Anruf verwerfen? Er wird nur als Abbruch notiert.\'))post(\'abbrechen\')">Falsche Nummer, Anruf abbrechen</button></div>';
}
function hAnsage() {
  return '<h2>Ansage vorlesen · ' + esc(Z.aktiv ? Z.aktiv.name : '') + '</h2><div class="ansage">' + esc(Z.texte.ansage || '') + '</div>' +
    '<button class="btn haupt voll" onclick="post(\'ja_erhalten\')">Ja erhalten, Aufnahme starten</button><button class="btn voll" onclick="post(\'ohne_aufnahme\')">Kein Ja, ohne Aufnahme weiter</button>' +
    '<p class="mut klein" style="margin-top:14px">' + esc(Z.texte.ansage_hinweis || '') + '</p><div class="neben"><button class="leise" onclick="post(\'abbrechen\')">Abbrechen</button></div>';
}
function hDiktat() {
  const l = Z.aktiv, a = Z.anruf || {};
  return '<h2>Diktat · ' + esc(l ? l.name : '') + ' · ' + ergMarke(a.ergebnis) + '</h2><div class="name">Jetzt ins Mac-Mikro sprechen</div><p class="mut" style="margin-top:8px">' + esc(Z.texte.diktat_tipp || '') + '</p>' +
    '<div class="pegel"><i id="pg"></i></div><div class="tx" id="tx">' + esc(Z.transkript || '…') + '</div>' +
    '<button class="btn haupt voll" onclick="post(\'diktat_stopp\')">Fertig</button>' +
    '<p class="mut klein" style="margin-top:10px">Stoppt von selbst nach ' + (Z.texte.stille_sekunden || 4) + ' Sekunden Stille. Mikro: <span id="mk">' + esc(Z.mikro) + '</span></p>' +
    '<div class="neben"><button class="leise" onclick="post(\'diktat_nochmal\')">Nochmal von vorn</button><button class="leise" onclick="post(\'diktat_ueberspringen\')">Ohne Diktat weiter</button></div>';
}
/* Pruefen: vorn steht nur, was zu diesem Ergebnis gehoert. Der Rest liegt unter "Mehr angeben",
   bleibt aber im Formular, damit speichern() immer dieselben Felder findet. */
function hPruefen() {
  const l = Z.aktiv, a = Z.anruf || {}, erg = a.ergebnis || '';
  const chips = (name, arr, multi) => '<div class="chips" data-f="' + name + '" data-multi="' + (multi ? 1 : 0) + '">' + arr.map(([v, t]) => '<span class="chip" data-v="' + esc(v) + '">' + esc(t) + '</span>').join('') + '</div>';
  const h = new Date(); const d = n => { const x = new Date(h.getTime() + n * 86400000); return x.toISOString().slice(0, 10); };
  const B = {
    grund: '<h2>Warum nicht erreicht?</h2>' + chips('grund', [['keiner_ran', 'Keiner ran'], ['besetzt', 'Besetzt'], ['mailbox', 'Mailbox'], ['nummer_falsch', 'Nummer falsch'], ['geschlossen', 'Geschlossen?']], false),
    wer: '<h2>Wer war dran?</h2>' + chips('rolle', [['Inhaber', 'Inhaber'], ['Chef', 'Chef / Leitung'], ['Mitarbeiter', 'Mitarbeiter'], ['unbekannt', 'Unbekannt']], false),
    wa: '<h2>WhatsApp erlaubt?</h2>' + chips('wa', [['ok', 'Ja, Nummer bekommen'], ['nein', 'Nein oder nicht gefragt'], ['optout', 'Will keine Nachrichten']], false) +
      '<div id="wablock" style="display:none"><input type="tel" id="wanr" placeholder="WhatsApp-Nummer" value="' + (l && /^\+491[5-7]/.test(l.tel) ? esc(l.tel) : '') + '"><p class="mut klein">Die Erlaubnis wird mit Zeit und Name gespeichert.</p></div>',
    wv: '<h2>Wann wieder anrufen?</h2>' + chips('wv', [['', 'Gar nicht'], [d(1), 'Morgen'], [d(3), 'In 3 Tagen'], [d(7), 'Nächste Woche'], [d(14), 'In 2 Wochen']], false) + '<input type="date" id="wvdat" aria-label="Anderes Datum">',
    einw: '<h2>Einwände gehört</h2>' + chips('einwaende', (Z.karten || []).map(k => [k.id, k.titel]), true),
  };
  const titel = { wer: 'Rolle', wa: 'WhatsApp', wv: 'Wiedervorlage', einw: 'Einwände' };
  const vorn = { spaeter: ['wv'], nicht_erreicht: ['grund'] }[erg] || ['wa'];
  const mehr = (erg === 'nicht_erreicht' ? ['wv'] : ['wer', 'wa', 'wv', 'einw']).filter(k => !vorn.includes(k));
  let s = '<h2>Gesprächsnotiz</h2><div class="name">' + esc(l ? l.name : '') + '</div><div style="margin-top:6px">' + ergMarke(erg) + '</div>';
  if (erg !== 'nicht_erreicht') {
    s += '<h2>Diktat</h2><textarea id="tx">' + esc(Z.transkript || '') + '</textarea><div class="neben"><button class="leise" onclick="post(\'diktat_nochmal\')">Nochmal diktieren</button></div>';
    if (Z.gespraech) s += '<p class="mut klein">Gespräch aufgezeichnet (' + Z.gespraech.split(' ').length + ' Wörter), wird mit gespeichert.</p>';
    s += '<h2>Mit wem gesprochen?</h2><input type="text" id="apname" placeholder="Name, falls genannt" autocomplete="off">';
  }
  s += vorn.map(k => B[k]).join('') + '<button class="btn haupt voll" id="speichern" onclick="speichern()">Speichern</button>';
  s += '<details><summary>Mehr angeben: ' + mehr.map(k => titel[k]).join(', ') + '</summary>' + mehr.map(k => B[k]).join('') + '</details>';
  return s + '<div class="neben"><button class="leise" onclick="if(confirm(\'Wirklich verwerfen?\'))post(\'abbrechen\')">Verwerfen</button></div>';
}
function initForm() {
  document.querySelectorAll('.chips[data-f]').forEach(g => {
    const multi = g.dataset.multi === '1';
    g.querySelectorAll('.chip').forEach(c => c.onclick = () => {
      if (!multi) g.querySelectorAll('.chip').forEach(x => x.classList.remove('an'));
      c.classList.toggle('an');
      if (g.dataset.f === 'wa') { const b = $('#wablock'); if (b) b.style.display = (c.dataset.v === 'ok' && c.classList.contains('an')) ? 'block' : 'none'; }
      if (g.dataset.f === 'wv') { const i = $('#wvdat'); if (i) i.value = c.dataset.v; }
    });
  });
  const a = Z.anruf || {};
  (a.einwaende || []).forEach(id => { const c = document.querySelector('.chips[data-f=einwaende] .chip[data-v="' + id + '"]'); if (c) c.classList.add('an'); });
  if (a.ergebnis === 'spaeter') { const c = document.querySelector('.chips[data-f=wv] .chip:nth-child(2)'); if (c) c.click(); }
  const wvd = $('#wvdat'); if (wvd) wvd.onchange = () => { document.querySelectorAll('.chips[data-f=wv] .chip').forEach(x => x.classList.remove('an')); };
  const wn = document.querySelector('.chips[data-f=wa] .chip[data-v=nein]'); if (wn) wn.classList.add('an');
  const ru = document.querySelector('.chips[data-f=rolle] .chip[data-v=unbekannt]'); if (ru) ru.classList.add('an');
}
function wert(f) { const c = document.querySelector('.chips[data-f=' + f + '] .chip.an'); return c ? c.dataset.v : ''; }
function werte(f) { return Array.from(document.querySelectorAll('.chips[data-f=' + f + '] .chip.an')).map(c => c.dataset.v); }
async function speichern() {
  const a = Z.anruf || {}; const tx = $('#tx'); const name = $('#apname');
  const rolle = wert('rolle'); const ap = (rolle && rolle !== 'unbekannt' ? rolle : '') + (name && name.value.trim() ? (rolle && rolle !== 'unbekannt' ? ', ' : '') + name.value.trim() : '');
  const wa = wert('wa'); const wanr = $('#wanr');
  if (wa === 'ok' && (!wanr || wanr.value.replace(/\D/g, '').length < 8)) { alert('WhatsApp-Nummer fehlt.'); return; }
  const wvd = $('#wvdat');
  const b = { ergebnis: a.ergebnis, diktat: tx ? tx.value : '', ansprechpartner: ap, einwaende: werte('einwaende'), nicht_erreicht_grund: wert('grund'), wiedervorlage: wvd && wvd.value ? wvd.value : wert('wv'), whatsapp: { ok: wa === 'ok', opt_out: wa === 'optout', von: ap || 'unbekannt', nummer: wanr ? wanr.value : '' } };
  const btn = $('#speichern'); if (btn) { btn.textContent = 'Speichert …'; btn.disabled = true; }
  await post('speichern', b);
}

/* ---------- Mac ---------- */
function schritte(ph) {
  const ix = { liste: 0, ansage: 1, aufnahme: 1, anruf: 1, diktat: 2, pruefen: 3 }[ph] || 0;
  return '<div class="schritte">' + ['Bereit', 'Anruf', 'Diktat', 'Prüfen'].map((x, i) => '<span' + (i === ix ? ' class="an"' : '') + '>' + x + '</span>').join('') + '</div>';
}
function angaben(l) {
  let s = ''; const feld = (k, v) => { if (v) s += '<div class="feld"><span>' + k + '</span><div>' + v + '</div></div>'; };
  feld('Anlass', anlass(l));
  feld('Zuletzt', zuletzt(l).replace(/^Zuletzt /, ''));
  feld('Kontakt', esc(l.ansprechpartner));
  feld('Notiz', esc(l.notiz));
  feld('Hinweis', (l.hinweise || []).map(esc).join('<br>'));
  feld('Branche', esc(l.branche));
  feld('Ort', esc(l.ort));
  feld('Website', l.website ? '<a href="' + esc(/^https?:/.test(l.website) ? l.website : 'http://' + l.website) + '" target="_blank" rel="noopener">' + esc(l.website.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '')) + '</a>' : '');
  feld('Über sich', esc(l.info_text));
  return s;
}
function leitfadenHtml() {
  const lf = Z.texte.leitfaden || []; if (!lf.length) return '';
  return (Z.texte.ziel ? '<p class="ziel"><span class="marker">' + esc(Z.texte.ziel) + '</span></p>' : '') + '<ol class="leitfaden">' + lf.map(x => '<li><div class="st">' + esc(x.schritt) + '</div><div class="sz">' + esc(x.satz) + '</div>' + (x.tipp ? '<div class="tp mut">' + esc(x.tipp) + '</div>' : '') + '</li>').join('') + '</ol>';
}
/* Laufende Werte (Uhr, Pegel, Mitschrift) stehen hier leer und kommen aus liveTeile(),
   sonst wuerde das Blatt bei jedem Wort neu gezeichnet und ein Klick ginge verloren. */
function mPhase(ph, l, a) {
  if (ph === 'liste') return '<p class="dran">Am Handy auf „Anrufen“ tippen. Diese Seite springt dann um.</p><div class="neben"><button class="leise" onclick="post(\'ueberspringen\',{id:\'' + idq(l.id) + '\'})">Heute überspringen</button></div>';
  if (ph === 'ansage') return '<h2>Ansage vorlesen</h2><div class="ansage">' + esc(Z.texte.ansage || '') + '</div>';
  if (ph === 'aufnahme') return '<h2><span class="punkt"></span> Aufnahme läuft · <span id="timer"></span></h2><div class="pegel"><i id="pg"></i></div><div class="tx" id="tx"></div><p class="mut klein">Mikro: <span id="mk"></span></p>';
  if (ph === 'anruf') return '<h2>Im Gespräch · <span id="timer"></span></h2><p class="mut">Nach dem Auflegen das Ergebnis am Handy antippen.</p>';
  if (ph === 'diktat') return '<h2>Diktat · ' + ergMarke(a.ergebnis) + '</h2><div class="gross">Jetzt sprechen</div><p class="mut">' + esc(Z.texte.diktat_tipp || '') + '</p><div class="pegel"><i id="pg"></i></div><div class="tx" id="tx"></div>' +
    '<button class="btn haupt" onclick="post(\'diktat_stopp\')">Fertig</button><p class="mut klein" style="margin-top:10px">Stoppt von selbst nach ' + (Z.texte.stille_sekunden || 4) + ' Sekunden Stille. Mikro: <span id="mk"></span></p><div class="neben"><button class="leise" onclick="post(\'diktat_nochmal\')">Nochmal von vorn</button></div>';
  return '<h2>Diktat · ' + ergMarke(a.ergebnis) + '</h2><div class="tx">' + esc(Z.transkript || 'Kein Diktat.') + '</div>' + (Z.gespraech ? '<p class="mut klein">Gespräch aufgezeichnet (' + Z.gespraech.split(' ').length + ' Wörter).</p>' : '') + '<p class="dran">Jetzt am Handy prüfen und speichern.</p>';
}
function mJetzt() {
  const ph = Z.phase, l = Z.aktiv || offeneLeads()[0], a = Z.anruf || {};
  const kopf = '<div class="kopfz"><h2>' + (ph === 'liste' ? 'Als Nächstes anrufen' : 'Gesprächsnotiz') + '</h2>' + schritte(ph) + '</div>';
  if (!l) return kopf + '<p class="leer">Die Liste ist für heute leer.</p>';
  const s = kopf + '<div class="name">' + esc(l.name) + '</div><div class="meta">' + leadMeta(l) + '</div><div class="tel-nr">' + esc(l.tel_anzeige) + '</div>';
  if (ph === 'liste') return s + angaben(l) + mPhase(ph, l, a) + det('leitfaden', 'Leitfaden für das Gespräch', leitfadenHtml());
  return s + mPhase(ph, l, a) + (ph === 'anruf' ? leitfadenHtml() : '') + det('angaben', 'Angaben zum Betrieb', angaben(l));
}
/* Einwand antippen: im Gespraech wird er als gehoert vermerkt (und zeigt die Antwort), sonst klappt nur die Antwort auf */
let offeneKarte = null;
function karteKlick(id) {
  if (Z.anruf) { offeneKarte = null; return post('einwand', { karte: id }); }
  offeneKarte = offeneKarte === id ? null : id; render();
}
function kartenHtml(a) {
  return (Z.karten || []).map(k => {
    const an = !!(a && a.einwaende && a.einwaende.includes(k.id)), offen = an || offeneKarte === k.id;
    return '<div class="karte' + (an ? ' an' : '') + '"><button class="kt" aria-expanded="' + offen + '" onclick="karteKlick(\'' + k.id + '\')">' + (a ? '<span class="box"></span>' : '') + esc(k.titel) + '</button>' +
      (offen ? '<div class="ka">' + esc(k.antwort || 'Antwort fehlt noch.') + '</div>' + (k.hinweis ? '<div class="kh"><span class="marker">' + esc(k.hinweis) + '</span></div>' : '') : '') + '</div>';
  }).join('');
}
function mNaechste() {
  const L = Z.liste || {}, alle = offeneLeads(), nf = L.nachfassen || [], erl = L.erledigt || [];
  const rest = Z.aktiv ? alle.filter(x => x.id !== Z.aktiv.id) : alle.slice(1);
  let s = '<h2>Danach auf der Liste</h2>';
  if (!rest.length) s += '<p class="mut">Sonst steht heute niemand mehr drauf.</p>';
  else s += rest.slice(0, 7).map((l, i) => '<div class="z"><span class="nr">' + (i + 2) + '</span><span class="zn">' + esc(l.name) + '</span><span class="zb mut klein">' + esc(l.ort || l.branche) + (anlass(l) ? ' · ' + anlass(l) : '') + '</span><span class="tel-nr">' + esc(l.tel_anzeige) + '</span></div>').join('') + (rest.length > 7 ? '<p class="mut klein" style="margin-top:10px">und ' + (rest.length - 7) + ' weitere</p>' : '');
  if (nf.length) s += det('nachfassen', 'WhatsApp noch zu schicken (' + nf.length + ')', nf.map(n => '<div class="z"><span class="zn">' + esc(n.name) + '</span><span class="zb mut klein">' + esc(n.von) + ' · ' + esc(n.nummer) + (n.laeuft ? ' · Text wird geschrieben' : '') + '</span></div>').join('') + '<p class="mut klein" style="margin-top:10px">Geschickt wird vom Handy aus.</p>');
  if (erl.length) s += det('erledigt', 'Heute erledigt (' + erl.length + ')', erledigtZeilen());
  return s;
}

/* ---------- Render ---------- */
const gezeichnet = {};
function setz(sel, html) { if (gezeichnet[sel] !== html) { gezeichnet[sel] = html; $(sel).innerHTML = html; } }
function liveTeile() {
  const t = $('#tx'); if (t && t.tagName !== 'TEXTAREA') t.textContent = Z.transkript || '…';
  const m = $('#mk'); if (m) m.textContent = Z.mikro;
  const pg = $('#pg'); if (pg) { const p = Math.max(0, Math.min(100, (Z.pegel + 60) * 100 / 55)); pg.style.width = p + '%'; }
  const ti = $('#timer'); if (ti && Z.anruf) ti.textContent = dauer(Z.anruf.zeit_start);
}
function render() {
  if (!Z) return;
  const ph = Z.phase, id = Z.anruf ? Z.anruf.id : null;
  const neu = gez.phase !== ph || gez.id !== id;
  const live = ph === 'diktat' || ph === 'aufnahme' || ph === 'anruf';
  document.body.dataset.phase = ph;
  if (MODE === 'handy') {
    const app = $('#app');
    $('#kopfstatus').innerHTML = (Z.hoerer_laeuft ? '<span class="punkt"></span> Mikro läuft · ' : '') + esc(Z.zeit);
    if (ph === 'pruefen') { if (neu) { app.innerHTML = hPruefen(); initForm(); window.scrollTo(0, 0); } }
    else if (live) { if (neu || (ph === 'anruf' && Z.v !== gez.v)) app.innerHTML = ph === 'diktat' ? hDiktat() : hAnruf(); liveTeile(); }
    else if (neu || Z.v !== gez.v) { app.innerHTML = ph === 'liste' ? hListe() : hAnsage(); if (neu) window.scrollTo(0, 0); }
  } else {
    const nf = ((Z.liste || {}).nachfassen || []).length;
    $('#datum').textContent = datumLang();
    $('#zeit').textContent = Z.zeit;
    $('#st-mikro').hidden = !Z.hoerer_laeuft;
    $('#stats').textContent = heuteSatz() + (nf ? ' · ' + nf + ' WhatsApp offen' : '');
    setz('#jetzt', mJetzt()); setz('#karten', kartenHtml(live || ph === 'ansage' ? Z.anruf : null)); setz('#naechste', mNaechste());
    const me = $('#meldung'); me.textContent = Z.meldung || ''; me.hidden = !Z.meldung;
    if (Z.url_handy) $('#url').textContent = Z.url_handy;
    liveTeile();
  }
  gez = { phase: ph, id: id, v: Z.v };
}
lade(); sse();
