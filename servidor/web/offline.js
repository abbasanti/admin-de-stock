'use strict';
/* Copia local de lo último que se vio y cola de cambios hechos sin conexión (incluidas las fotos). */
const DB = (() => {
  const memory = {cache: new Map(), outbox: new Map()};
  const open = new Promise(done => {
    try {
      const r = indexedDB.open('pedidos', 1);
      r.onupgradeneeded = () => { r.result.createObjectStore('cache'); r.result.createObjectStore('outbox'); };
      r.onsuccess = () => done(r.result);
      r.onerror = () => done(null);
    } catch (e) { done(null); }
  });
  async function run(name, mode, fn) {
    const db = await open;
    if (!db) return null;
    return new Promise((done, fail) => {
      const t = db.transaction(name, mode), req = fn(t.objectStore(name));
      t.oncomplete = () => done(req.result);
      t.onerror = t.onabort = () => fail(t.error);
    });
  }
  return {
    async get(name, key) { return (await open) ? run(name, 'readonly', s => s.get(key)) : memory[name].get(key); },
    async set(name, key, value) { return (await open) ? run(name, 'readwrite', s => s.put(value, key)) : memory[name].set(key, value); },
    async del(name, key) { return (await open) ? run(name, 'readwrite', s => s.delete(key)) : memory[name].delete(key); },
    async all(name) { return (await open) ? run(name, 'readonly', s => s.getAll()) : [...memory[name].values()]; },
    async clear(name) { return (await open) ? run(name, 'readwrite', s => s.clear()) : memory[name].clear(); },
  };
})();

const newId = () => [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
const OFFLINE_ERROR = 'No hay conexión con la computadora central';
let OFFLINE = false;

// Un solo pedido HTTP. Lanza un error con .network si no llegó al servidor.
async function send(path, {method, token, body, file, opId}) {
  const headers = {'X-App': '1'};
  if (token) headers['X-Token'] = token;
  if (opId) headers['X-Op-Id'] = opId;
  let payload;
  if (file) { payload = new FormData(); payload.append('file', file.blob, file.name); }
  else if (body) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), file ? 90000 : 15000);
  let r, data;
  try {
    r = await fetch('/api' + path, {method, headers, body: payload, signal: stop.signal});
    data = await r.json().catch(() => ({}));
  } catch (e) {
    OFFLINE = true;
    const err = new Error(OFFLINE_ERROR); err.network = true; throw err;
  } finally { clearTimeout(timer); }
  OFFLINE = false;
  if (!r.ok) {
    let m = data.detail || 'Error ' + r.status;
    if (Array.isArray(m)) m = 'Revisá los datos: ' + m.map(x => x.msg.replace('Value error, ', '')).join(', ');
    const err = new Error(m); err.status = r.status; throw err;
  }
  return data;
}

// Un cambio puede traer fotos para el producto que recién se crea.
async function perform(op, token) {
  const data = await send(op.path, {...op, token});
  for (const [n, file] of (op.photos || []).entries())
    await send(`/requests/${data.id}/photos`, {method: 'POST', token, file, opId: `${op.opId}-${n}`});
  return data;
}

const pending = async () => (await DB.all('outbox')).sort((a, b) => a.order - b.order);
let flushing = null;
function flush(current) {
  return flushing || (flushing = (async () => {
    const failed = [];
    for (const op of await pending()) {
      try {
        try { await perform(op, op.token); }
        catch (e) {
          // La sesión venció: se reenvía con la nueva solo si es la misma persona.
          if (e.status !== 401 || !current.token || current.user !== op.user) throw e;
          await perform(op, current.token);
        }
      } catch (e) {
        if (e.network || e.status === 401 || e.status >= 500) break;
        failed.push(`${op.label}: ${e.message}`);
      }
      await DB.del('outbox', op.opId);
    }
    return failed;
  })().finally(() => flushing = null));
}
