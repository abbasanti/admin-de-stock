'use strict';
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const store = {get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set: (k, v) => { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) {} }};
let TOKEN = store.get('token'), ME = null, tab = 'faltantes', VER = 0, DIRTY = false, SEARCH = '';
let DATA = {};

const TOAST = $('#toast');
function toast(msg, err) {
  const t = TOAST; t.textContent = msg;
  // Dentro de un diálogo abierto, para que no quede tapado.
  ($('#dlg').open ? $('#dlg') : document.body).appendChild(t);
  t.className = 'on' + (err ? ' err' : ''); clearTimeout(t._t); t._t = setTimeout(() => t.className = '', err ? 5000 : 2200);
}
// Cosas que solo tienen sentido con conexión: no se guardan para después.
const ONLINE_ONLY = /^\/(login|logout|files|backup|restore|supplier-excel)/;
async function api(path, {method, body, file, photos, label = 'Cambio'} = {}) {
  method = method || (body || file ? 'POST' : 'GET');
  try {
    if (method === 'GET') {
      const key = (TOKEN || '') + path;
      try {
        const data = await send(path, {method, token: TOKEN});
        if (!/^\/(version|notices)/.test(path)) DB.set('cache', key, data).catch(() => {});
        return data;
      } catch (e) {
        const saved = e.network && !/^\/(version|notices)/.test(path) && await DB.get('cache', key);
        if (saved) return saved;
        throw e;
      }
    }
    const op = {opId: newId(), order: Date.now() + Math.random(), path, method, body, file, photos, label, token: TOKEN, user: ME?.id};
    if (ONLINE_ONLY.test(path)) return await perform({...op, opId: null}, TOKEN);
    // Si ya hay cambios en espera, este va detrás para respetar el orden.
    if ((await pending()).length) await flushNow();
    if (!(await pending()).length) {
      try { return await perform(op, TOKEN); } catch (e) { if (!e.network) throw e; }
    }
    await DB.set('outbox', op.opId, op);
    toast('Sin conexión: se envía solo cuando vuelva el Wi-Fi');
    netStatus();
    return {queued: true};
  } catch (e) {
    if (e.status === 401 && path !== '/me') logoutLocal();
    throw e;
  }
}
async function flushNow() {
  const failed = await flush({token: TOKEN, user: ME?.id});
  if (failed.length) alert('Estos cambios hechos sin conexión no se pudieron aplicar:\n\n' + failed.join('\n'));
  return netStatus();
}
async function netStatus() {
  const n = (await pending()).length, el = $('#net');
  el.hidden = !n && !OFFLINE;
  el.textContent = (OFFLINE ? 'Sin conexión' : 'Enviando') + (n ? ` · ${n} cambio(s) por enviar (tocá para verlos)` : ' · se muestra lo último guardado');
}
const can = (...p) => p.some(x => ME.perms.includes(x));
const fmt = d => d ? new Date(d.replace(' ', 'T') + 'Z').toLocaleString('es-AR', {dateStyle: 'short', timeStyle: 'short'}) : '';
const qtyText = q => q == null ? '—' : q;
function parseQty(v, empty = null) {
  v = String(v).trim();
  if (v === '') return empty;
  if (v === '-' || v === '—') return null;
  if (!/^\d+$/.test(v) || (+v === 0 && empty !== 0)) throw new Error('La cantidad tiene que ser un número entero o una raya (-)');
  return +v;
}
const prodText = p => `<b>${esc(p.description)}</b> ${esc(p.brand)} <small>${esc(p.specs)}</small> × <b>${qtyText(p.quantity)}</b>`;
const options = (list, sel, first) => (first != null ? `<option value="">${esc(first)}</option>` : '') +
  list.map(o => `<option value="${esc(o.id)}" ${o.id == sel ? 'selected' : ''}>${esc(o.name)}</option>`).join('');
const btn = (act, text, attrs = '', cls = 's') => `<button type="button" class="${cls}" data-act="${act}" ${attrs}>${text}</button>`;
const prodFields = (p = {}) => `<input name="description" placeholder="Producto (ej: Térmica bipolar 20A)" value="${esc(p.description)}" required>
  <div class="row"><input name="brand" placeholder="Marca" value="${esc(p.brand)}"><input name="specs" placeholder="Características" value="${esc(p.specs)}">
  <input name="quantity" inputmode="text" placeholder="Cantidad (- si no sabés)" value="${p.id ? (p.quantity ?? '-') : ''}"></div>`;
const fieldsOf = el => Object.fromEntries([...el.querySelectorAll('[name]')].map(i => [i.name, i.type === 'checkbox' ? i.checked : i.value.trim()]));
function product(el) {
  const f = fieldsOf(el);
  if (!f.description) throw new Error('Falta el producto');
  return {description: f.description, brand: f.brand, specs: f.specs, quantity: parseQty(f.quantity)};
}
function item(el) {
  return {...product(el), missing_quantity: parseQty(fieldsOf(el).missing, 0)};
}
// Todos los productos cargados en un formulario (los bloques vacíos se ignoran).
function items(form) {
  return [...form.querySelectorAll('[data-prod]')].filter(b => b.querySelector('[name=description]').value.trim()).map(item);
}
const prodBlock = (more = false) => `<div class="prod" data-prod>${DATA.itemInputs()}${more ? btn('prod-less', '✕ Quitar este producto') : ''}</div>`;
const prodList = () => `<div>${prodBlock()}</div>${btn('prod-more', '＋ Agregar otro producto')}`;

/* ---------- Diálogos ---------- */
function dialog(title, html, onOk, okText = 'Guardar') {
  const d = $('#dlg');
  d.innerHTML = `<form method="dialog"><h3>${esc(title)}</h3>${html}<div class="actions">
    ${onOk ? `<button class="p" value="ok">${okText}</button>` : ''}<button type="button" data-close>Cerrar</button></div></form>`;
  d.querySelector('[data-close]').onclick = () => d.close();
  d.querySelector('form').onsubmit = async e => {
    e.preventDefault();
    try { await onOk(d); d.close(); await render(); } catch (err) { toast(err.message, true); }
  };
  if (!d.open) d.showModal();
}
async function newSupplier(select) {
  const name = prompt('Nombre del proveedor nuevo');
  if (!name || !name.trim()) return;
  const contact = prompt('Contacto (opcional)') || '';
  const {id} = await api('/suppliers', {body: {name, contact}});
  DATA.sups = await api('/suppliers');
  select.innerHTML = options(DATA.sups, id, 'Sin proveedor todavía');
}
const supplierPicker = (sel, attrs = '') => `<div class="actions" style="flex-wrap:nowrap"><select name="supplier_id" ${attrs}>${options(DATA.sups, sel, 'Sin proveedor todavía')}</select>${btn('new-supplier', '＋ Proveedor')}</div>`;

/* ---------- Excel de pedidos a proveedores ---------- */
async function makeExcel(asked) {
  const {url} = await api('/supplier-excel', {method: 'POST', body: {asked}});
  dialog('Excel listo', `<p><a class="btn" href="${url}" target="_blank">📄 Descargar Excel</a></p><p><small>El enlace dura 5 minutos.</small></p>`);
}
// Si algún pedido ya salió en un Excel anterior, antes se pregunta a quién ya se le pidió.
async function emitExcel() {
  const orders = await api('/supplier-excel');
  if (!orders.length) return toast('No hay productos en pedidos a proveedores', true);
  const printed = orders.filter(o => o.printed);
  if (!printed.length) return makeExcel(null);
  dialog('¿A qué proveedores ya se les pidió?', printed.map(o => `<label><input type="checkbox" data-asked="${o.id}" ${o.asked || o.status === 'enviado' ? 'checked' : ''}>${esc(o.supplier || 'Sin proveedor')} · pedido #${o.id}</label>`).join(''),
    async d => {
      const asked = [...d.querySelectorAll('[data-asked]:checked')].map(c => +c.dataset.asked);
      // Se abre cuando este cuadro ya se cerró.
      setTimeout(() => makeExcel(asked).catch(e => toast(e.message, true)));
    }, 'Emitir Excel');
}

/* ---------- Archivos y fotos ---------- */
async function showFile(name) {
  const {url} = await api(`/files/${encodeURIComponent(name)}/link`, {method: 'POST'});
  const img = /\.(jpe?g|png|webp)$/i.test(name);
  dialog('Archivo', `${img ? `<img class="big" src="${url}">` : ''}<p><a class="btn" href="${url}" target="_blank">Abrir ${img ? 'en grande' : 'archivo'}</a></p>`);
}
async function loadThumbs() {
  for (const i of document.querySelectorAll('img[data-file]:not([src])')) {
    api(`/files/${encodeURIComponent(i.dataset.file)}/link`, {method: 'POST'}).then(r => i.src = r.url).catch(() => {});
  }
}
async function shrink(file) {
  const img = new Image(); img.src = URL.createObjectURL(file);
  await img.decode();
  const s = Math.min(1, 1600 / Math.max(img.width, img.height));
  const cv = document.createElement('canvas');
  cv.width = Math.round(img.width * s); cv.height = Math.round(img.height * s);
  cv.getContext('2d').drawImage(img, 0, 0, cv.width, cv.height);
  URL.revokeObjectURL(img.src);
  return new Promise(r => cv.toBlob(r, 'image/jpeg', 0.8));
}
// La foto se sube en el momento y queda en ese producto, sin lista intermedia.
const photoButtons = id => `<label class="btn">📷 Sacar foto<input type="file" accept="image/*" capture="environment" hidden data-photo="${id}"></label>
  <label class="btn">🖼️ Galería<input type="file" accept="image/*" multiple hidden data-photo="${id}"></label>`;
const thumbs = list => list.length ? `<div class="actions">${list.map(f => `<img class="ph" data-file="${esc(f)}" data-act="file" data-name="${esc(f)}" alt="foto">`).join('')}</div>` : '';
const upload = (file, name = file.name || 'foto.jpg') => ({blob: file, name});

/* ---------- Vistas ---------- */
const APPR = {pendiente: ['w', 'Esperando aprobación'], aprobado: ['ok', 'Aprobado'], rechazado: ['no', 'Rechazado']};
const apprTag = r => r.approval ? `<span class="tag ${APPR[r.approval][0]}">${APPR[r.approval][1]}</span>` : '';
const answer = r => r.answer ? `<div><small>Respuesta de ${esc(r.answered_by)}: ${esc(r.answer)}</small></div>` : '';
const STAGE = {pendiente_local: ['faltantes', 'local'], pendiente_deposito: ['faltantes', 'deposito'], pendiente_proveedor: ['faltantes', 'proveedor'], en_pedido: ['proveedor']};
const reqById = id => DATA.reqs.find(r => r.id == id) || DATA.lines.find(r => r.id == id);

function requestCard(r, selectable) {
  const mine = can(...STAGE[r.status]);
  return `<div class="card find">
    ${selectable ? `<input type="checkbox" class="chk" value="${r.id}">` : ''}${prodText(r)}<br>
    <small>${esc(r.created_by)} · ${fmt(r.created_at)}</small> ${apprTag(r)}${answer(r)}${thumbs(r.photos)}
    <div class="actions">
    ${r.status === 'pendiente_local' && can('local') ? btn('local-yes', 'Hay en el local', `data-id="${r.id}"`, 'g') + btn('local-no', 'No hay → buscar en depósito', `data-id="${r.id}"`, 'r') : ''}
    ${!r.approval && can('faltantes', 'proveedor', 'local') ? btn('ask-one', 'Mandar a aprobación', `data-id="${r.id}"`) : ''}
    ${r.status === 'pendiente_deposito' && can('deposito') ? btn('dep-yes', 'Hay en depósito', `data-id="${r.id}"`, 'g') + btn('dep-no', 'No hay → pedir al proveedor', `data-id="${r.id}"`, 'r') : ''}
    ${mine ? btn('req-edit', 'Editar', `data-id="${r.id}"`) + btn('req-del', 'Eliminar', `data-id="${r.id}"`) : ''}
    ${can('faltantes', 'local', 'proveedor', 'deposito') ? photoButtons(r.id) : ''}</div></div>`;
}

const newPhotos = `<label><small>Fotos (opcional)</small><input type="file" accept="image/*" multiple data-new-photos></label>`;
const VIEWS = {
  faltantes: {title: 'Faltantes', show: () => true, async html() {
    DATA.reqs = await api('/requests');
    if (can('proveedor')) DATA.sups = await api('/suppliers');
    const dep = DATA.reqs.filter(r => r.status === 'pendiente_deposito');
    const sup = DATA.reqs.filter(r => r.status === 'pendiente_proveedor');
    const select = can('faltantes', 'proveedor', 'local');
    return `${can('faltantes') ? `<form class="card" id="f-req"><h3>Avisar faltante</h3>${prodFields()}${newPhotos}
      <div class="actions">${btn('req-add', 'Revisar en el local', 'data-route="local"', 'p')}
      ${btn('req-add', 'Revisar en depósito', 'data-route="deposito"', '')}
      ${btn('req-add', 'Poco stock: pedir sin revisar depósito', 'data-route="proveedor"', '')}
      ${btn('req-add', 'Mandar a aprobación', 'data-route="aprobacion"', 'g')}</div></form>` : ''}
      <h2>Para revisar en depósito (${dep.length})</h2>${dep.map(r => requestCard(r)).join('') || '<p>Nada pendiente.</p>'}
      <h2>Para pedir al proveedor (${sup.length})</h2>
      ${sup.length && select ? `<div class="card"><small>Tildá productos de la lista.</small>
        ${can('proveedor') ? `${supplierPicker(null)}${btn('make-order', 'Armar pedido', '', 'g')}` : ''}
        <input name="question" placeholder="Comentario para el jefe (opcional)">${btn('ask', 'Mandar a aprobación', '', 'p')}</div>` : ''}
      ${sup.map(r => requestCard(r, select)).join('') || '<p>Nada pendiente.</p>'}`;
  }},

  stock: {title: 'Stock local', show: () => can('faltantes', 'local'), async html() {
    DATA.reqs = await api('/requests');
    const list = DATA.reqs.filter(r => r.status === 'pendiente_local');
    return `${can('faltantes') ? `<form class="card"><h3>Revisar stock en el local</h3>${prodFields()}${newPhotos}
      ${btn('req-add', 'Pedir que lo revisen', 'data-route="local"', 'p')}
      <div><small>Si no hay en el local se busca en el depósito, y si tampoco hay se pide al proveedor.</small></div></form>` : ''}
      <h2>Para revisar en el local (${list.length})</h2>${list.map(r => requestCard(r)).join('') || '<p>Nada pendiente.</p>'}`;
  }},

  aprobaciones: {title: 'Aprobaciones', show: () => can('aprobar'), async html() {
    DATA.reqs = await api('/requests'); DATA.lines = [];
    const list = DATA.reqs.filter(r => r.approval === 'pendiente');
    return '<p><small>Al aprobar, el producto pasa solo a Pedidos a proveedor.</small></p>' + (list.map(r => `<div class="card find" data-form>${prodText(r)}<p>${esc(r.question)}</p>
      ${r.brand ? `<span class="tag">${esc(r.brand)}: ${r.brand_times} movimientos y ${r.brand_units} unidades en 90 días</span>` : ''}
      ${thumbs(r.photos)}
      <div class="row"><input name="quantity" value="${r.quantity ?? '-'}" aria-label="Cantidad a pedir"><input name="comment" placeholder="Comentario"></div>
      <div class="actions">${btn('decide', 'Aprobar', `data-id="${r.id}" data-d="aprobado"`, 'g')}${btn('decide', 'Rechazar', `data-id="${r.id}" data-d="rechazado"`, 'r')}</div></div>`).join('')
      || '<p>No hay consultas pendientes.</p>');
  }},

  proveedores: {title: 'Pedidos a proveedor', show: () => can('proveedor', 'recibir', 'facturas'), async html() {
    const [sups, orders] = await Promise.all([api('/suppliers'), api('/supplier-orders')]);
    DATA.sups = sups; DATA.orders = orders; DATA.lines = orders.flatMap(o => o.lines); DATA.reqs = [];
    return `${can('proveedor') ? `<div class="card">${btn('excel', '📄 Emitir Excel de pedidos', '', 'g')}</div><div class="card"><h3>Nuevo pedido vacío</h3>${supplierPicker(null)}${btn('empty-order', 'Crear', '', 'p')}
      <div><small>Para armarlo con los faltantes, tildalos en la pestaña Faltantes.</small></div></div>` : ''}
      ${orders.map(o => {
        const sent = o.status !== 'pendiente';
        return `<div class="card find"><h3>Pedido #${o.id} · ${esc(o.supplier || 'Sin proveedor')} <span class="tag ${sent ? 'ok' : 'w'}">${sent ? 'Enviado' : 'Sin enviar'}</span></h3>
        <small>${esc(o.created_by)} · ${fmt(o.created_at)}</small>
        ${can('proveedor') ? supplierPicker(o.supplier_id, `data-order-supplier="${o.id}"`) : ''}
        ${o.lines.map(l => `<div class="item">${prodText(l)} ${apprTag(l)}${answer(l)}${thumbs(l.photos)}
          <div class="actions">
          ${can('recibir') && sent ? btn('receive', '✓ Llegó', `data-id="${l.id}"`, 's g') : ''}
          ${can('proveedor') ? btn('req-edit', 'Editar', `data-id="${l.id}"`) + btn('other', 'Otro proveedor', `data-id="${l.id}"`) +
            btn('unorder', 'Quitar del pedido', `data-id="${l.id}"`) + btn('req-del', 'Eliminar', `data-id="${l.id}"`) +
            (!l.approval ? btn('ask-one', 'Mandar a aprobación', `data-id="${l.id}"`) : '') + photoButtons(l.id) : ''}</div></div>`).join('') || '<p>Sin productos.</p>'}
        ${can('proveedor') ? `<details><summary>＋ Agregar producto</summary><div data-form>${prodFields()}${btn('line-add', 'Agregar', `data-id="${o.id}"`, 'p')}</div></details>` : ''}
        ${o.invoices.map(f => `<div class="item">Factura ${esc(f.number)} ${btn('file', 'Ver', `data-name="${esc(f.file)}"`)} <small>${fmt(f.uploaded_at)}</small></div>`).join('')}
        ${can('facturas') ? `<div class="item" data-form><div class="row"><input name="number" placeholder="N° de factura"><input type="file" name="invoice"></div>${btn('invoice', 'Subir factura', `data-id="${o.id}"`)}</div>` : ''}
        <div class="actions item">
          ${can('proveedor') ? (sent ? btn('so-status', 'Volver a “sin enviar”', `data-id="${o.id}" data-s="pendiente"`) : btn('so-status', 'Marcar como enviado', `data-id="${o.id}" data-s="enviado"`, 's p')) : ''}
          ${can('recibir') ? btn('so-status', 'Llegó todo', `data-id="${o.id}" data-s="recibido"`, 's g') : ''}
          ${can('proveedor') ? btn('so-del', 'Eliminar pedido', `data-id="${o.id}"`, 's r') : ''}</div></div>`;
      }).join('') || '<p>No hay pedidos a proveedores abiertos.</p>'}`;
  }},

  pedidos: {title: 'Pedidos de clientes', show: () => can('pedidos', 'estados'), async html() {
    const [orders, custs] = await Promise.all([api('/orders'), api('/customers')]);
    DATA.corders = orders; DATA.custs = custs;
    const custOpts = custs.filter(c => c.customer_number !== 'MOSTRADOR').map(c => ({id: c.id, name: (c.customer_number ? c.customer_number + ' · ' : '') + c.name}));
    const custSelect = first => `<div class="actions" style="flex-wrap:nowrap"><select name="customer_id" data-cust>${options(custOpts, null, first)}</select>${can('clientes') ? btn('cust-new', '＋ Cliente') : ''}</div>
      <div class="actions" style="flex-wrap:nowrap"><select name="subclient"><option value="">Sin subcliente</option></select>${can('clientes') ? btn('sub-new', '＋ Subcliente') : ''}</div>`;
    const itemInputs = it => `${prodFields(it)}<label><small>Cuánto falta en el local (0 = nada, - = no sé)</small><input name="missing" value="${it ? (it.missing_quantity ?? '-') : '0'}"></label>`;
    DATA.itemInputs = itemInputs;
    return `${can('pedidos') ? `
      <form class="card" style="border-left:5px solid #f59e0b"><h3>⚡ Pedido en el momento</h3>${custSelect('Consumidor final (mostrador)')}
        ${prodList()}<div>${btn('quick-create', 'Crear pedido en el momento', '', 'g')}</div></form>
      <form class="card"><h3>Nuevo pedido</h3>${custSelect('— Elegir cliente —')}<input name="notes" placeholder="Notas">
        ${prodList()}<div>${btn('order-add', 'Crear pedido', '', 'p')}</div></form>` : ''}
      ${orders.map(o => `<div class="card find"><h3>#${o.id} · ${o.customer_number && o.customer_number !== 'MOSTRADOR' ? 'N° ' + esc(o.customer_number) + ' · ' : ''}${esc(o.customer)}
        <span class="tag">${o.kind === 'sociedad' ? 'Sociedad' : 'Persona'}</span> ${o.order_type === 'al_momento' ? '<span class="tag w">⚡ En el momento</span>' : ''}</h3>
        ${o.subclient ? `<small>Subcliente: <b>${esc(o.subclient)}</b></small><br>` : ''}
        ${can('estados') ? `<select data-order-status="${o.id}">${options([{id: 'pendiente_armado', name: 'Pendiente de armado'}, {id: 'armado', name: 'Armado'}, {id: 'entregado', name: 'Entregado'}], o.status)}</select>` : `<span class="tag">${esc(o.status.replace('_', ' '))}</span>`}
        <small>${esc(o.notes)} · ${esc(o.created_by)} · ${fmt(o.created_at)}</small>
        <div>Factura del cliente: ${o.invoice_file ? btn('file', 'Ver', `data-name="${esc(o.invoice_file)}"`) : 'sin cargar'}
          ${can('pedidos') ? `<label class="btn">Subir<input type="file" hidden data-order-invoice="${o.id}"></label>` : ''}</div>
        ${o.items.map(i => `<div class="item">${prodText(i)} ${i.missing_quantity !== 0 ? `<span class="tag no">faltan ${qtyText(i.missing_quantity)}</span>` : ''}
          <div class="actions"><select data-item-status="${i.id}" style="width:auto">${options([{id: 'pendiente_guardado', name: 'Pendiente de guardado'}, {id: 'en_pedido', name: 'En el pedido'}, {id: 'faltante_stock', name: 'Faltante de stock'}], i.status)}</select>
          ${can('pedidos') ? btn('item-edit', 'Editar', `data-id="${i.id}"`) + btn('item-del', 'Eliminar', `data-id="${i.id}"`) : ''}</div></div>`).join('')}
        ${can('pedidos') ? `<details><summary>＋ Agregar producto</summary><div data-form>${itemInputs()}${btn('item-add', 'Agregar', `data-id="${o.id}"`, 'p')}</div></details>
          ${btn('order-del', 'Eliminar pedido', `data-id="${o.id}"`, 's r')}` : ''}</div>`).join('') || '<p>No hay pedidos abiertos.</p>'}`;
  }},

  clientes: {title: 'Clientes', show: () => can('clientes'), async html() {
    DATA.custs = await api('/customers');
    return `<div class="card">${btn('cust-new', '＋ Nuevo cliente', '', 'p')}</div>` +
      DATA.custs.filter(c => c.customer_number !== 'MOSTRADOR').map(c => `<div class="card find"><h3>${c.customer_number ? 'N° ' + esc(c.customer_number) + ' · ' : ''}${esc(c.name)} <span class="tag">${c.kind === 'sociedad' ? 'Sociedad' : 'Persona'}</span></h3>
        <small>${esc(c.phone)}</small>
        ${c.subclients.map(s => `<div class="item">${esc(s.name)} ${btn('sub-del', 'Quitar', `data-id="${s.id}"`)}</div>`).join('') || '<div class="item"><small>Sin subclientes</small></div>'}
        <div class="actions">${btn('sub-new', '＋ Subcliente', `data-id="${c.id}"`)}${btn('cust-edit', 'Editar', `data-id="${c.id}"`)}${btn('cust-del', 'Eliminar', `data-id="${c.id}"`)}</div></div>`).join('');
  }},

  historial: {title: 'Historial', show: () => can('historial'), async html() {
    const h = await api('/history');
    const files = list => list.map(f => btn('file', 'Factura ' + esc(f.number), `data-name="${esc(f.file)}"`)).join('');
    const NAMES = {resuelto_local: 'Había en el local', resuelto_deposito: 'Había en depósito', recibido: 'Recibido'};
    return `<h2>Pedidos de clientes</h2>${h.orders.map(o => `<div class="card find">#${o.id} · ${esc(o.customer)}${o.subclient ? ' → ' + esc(o.subclient) : ''}
        <span class="tag">Entregado</span> <small>${fmt(o.closed_at)}</small>
        ${o.items.map(i => `<div class="item">${prodText(i)}</div>`).join('')}
        ${o.invoice_file ? btn('file', 'Factura', `data-name="${esc(o.invoice_file)}"`) : ''}
        ${can('estados') ? btn('order-restore', 'Reabrir', `data-id="${o.id}"`) : ''}</div>`).join('') || '<p>Vacío</p>'}
      <h2>Pedidos a proveedores</h2>${h.supplier_orders.map(o => `<div class="card find">#${o.id} · ${esc(o.supplier || 'Sin proveedor')}
        <span class="tag">Recibido</span> <small>${fmt(o.closed_at)}</small>
        ${o.lines.map(l => `<div class="item">${prodText(l)}</div>`).join('')}${can('facturas') ? files(o.invoices) : ''}</div>`).join('') || '<p>Vacío</p>'}
      <h2>Faltantes resueltos</h2>${h.requests.map(r => `<div class="card find">${prodText(r)} <span class="tag">${NAMES[r.status]}</span>
        <small>${esc(r.closed_by)} · ${fmt(r.closed_at)}</small>${answer(r)}
        ${r.status !== 'recibido' && can('faltantes') ? btn('req-restore', 'Reabrir', `data-id="${r.id}"`) : ''}</div>`).join('') || '<p>Vacío</p>'}`;
  }},

  usuarios: {title: 'Usuarios', show: () => ME.admin, async html() {
    const u = await api('/users'); DATA.users = u;
    const role = id => u.roles.find(r => r.id === id)?.name || 'Sin rol';
    return `<div class="card">${btn('user-new', '＋ Nuevo usuario', '', 'p')}</div>` + (u.users.map(x => `<div class="card find"><h3>${esc(x.name)} <small>${esc(x.username)}</small>
      <span class="tag w">${esc(role(x.role_id))}</span> ${x.active ? '' : '<span class="tag no">Desactivado</span>'}</h3>
      <div class="actions">${btn('user-edit', 'Editar', `data-id="${x.id}"`)}${btn('user-del', 'Quitar', `data-id="${x.id}"`)}</div></div>`).join('') || '<p>Todavía no hay usuarios.</p>') +
      `<h2>Roles</h2>${u.roles.map(r => `<div class="card find"><h3>${esc(r.name)} ${r.admin ? '<span class="tag w">Acceso total en red local</span>' : ''}</h3>
      <small>${r.perms.map(p => esc(u.perms[p])).join(' · ') || 'Solo ver faltantes'}</small>
      ${r.fixed ? '' : `<div class="actions">${btn('role-edit', 'Editar permisos', `data-id="${r.id}"`)}${btn('role-del', 'Quitar', `data-id="${r.id}"`)}</div>`}</div>`).join('')}
      <div class="card">${btn('role-new', '＋ Nuevo rol')}</div>`;
  }},

  respaldo: {title: 'Respaldo', show: () => ME.admin, async html() {
    return `<div class="card"><h3>Guardar un respaldo</h3><p>Un archivo .zip con clientes, pedidos, faltantes, historial, usuarios, facturas y fotos.</p>
      ${btn('backup', 'Crear respaldo .zip', '', 'p')}<p><small>Guardalo en un pendrive, un disco externo o la nube. También queda una copia en la carpeta data/backups de la central.</small></p></div>
      <div class="card" data-form><h3>Restaurar o traer datos de otra computadora</h3>
      <p>Elegí un respaldo. <b>Reemplaza todos los datos que hay ahora en este servidor.</b></p>
      <input type="file" accept="application/zip,.zip" name="zip">${btn('restore', 'Restaurar', '', 's r')}</div>`;
  }},

  config: {title: 'Configuración', show: () => can('config'), async html() {
    const s = await api('/settings');
    return `<div class="card" data-form><label>Días que se conserva el historial (0 = para siempre)<input name="days" type="number" min="0" value="${s.history_retention_days}"></label>
      <label><input type="checkbox" name="approval" ${s.approval_required ? 'checked' : ''}>Exigir aprobación antes de enviar un pedido al proveedor</label>
      ${btn('save-config', 'Guardar', '', 'p')}</div>`;
  }},
};

function userDialog(u) {
  dialog(u ? 'Editar usuario' : 'Nuevo usuario', `<input name="name" placeholder="Nombre" value="${esc(u?.name)}">
    <input name="username" placeholder="Usuario para ingresar" autocapitalize="off" value="${esc(u?.username)}">
    <input name="password" type="password" autocomplete="new-password" placeholder="${u ? 'Clave nueva (vacío = no cambiar)' : 'Clave (mínimo 6)'}">
    <label><small>Rol</small><select name="role_id">${options(DATA.users.roles, u?.role_id, '— Elegir rol —')}</select></label>
    <label><input type="checkbox" name="active" ${!u || u.active ? 'checked' : ''}>Activo</label>`,
    async d => {
      const f = fieldsOf(d);
      if (!f.role_id) throw new Error('Elegí un rol');
      await api(u ? '/users/' + u.id : '/users', {method: u ? 'PUT' : 'POST', body: {...f, role_id: +f.role_id}});
    });
}
function roleDialog(r) {
  dialog(r ? 'Editar rol' : 'Nuevo rol', `<input name="name" placeholder="Nombre del rol" value="${esc(r?.name)}">
    <label><input type="checkbox" name="admin" ${r?.admin ? 'checked' : ''}><b>Acceso total</b> (usuarios, roles y respaldo, dentro de la red local)</label>
    ${Object.entries(DATA.users.perms).map(([k, v]) => `<label><input type="checkbox" data-perm="${k}" ${r?.perms.includes(k) ? 'checked' : ''}>${esc(v)}</label>`).join('')}`,
    async d => {
      const f = fieldsOf(d);
      const body = {name: f.name, admin: f.admin, perms: [...d.querySelectorAll('[data-perm]:checked')].map(c => c.dataset.perm)};
      await api(r ? '/roles/' + r.id : '/roles', {method: r ? 'PUT' : 'POST', body});
    });
}
function custDialog(c) {
  dialog(c ? 'Editar cliente' : 'Nuevo cliente', `<input name="name" placeholder="Nombre o razón social" value="${esc(c?.name)}">
    <input name="customer_number" placeholder="N° de cliente" value="${esc(c?.customer_number)}"><input name="phone" placeholder="Teléfono" value="${esc(c?.phone)}">
    <select name="kind">${options([{id: 'persona', name: 'Persona'}, {id: 'sociedad', name: 'Sociedad'}], c?.kind)}</select>`,
    async d => { await api(c ? '/customers/' + c.id : '/customers', {method: c ? 'PUT' : 'POST', body: fieldsOf(d)}); });
}
function fillSubclients(form, selected) {
  const c = DATA.custs.find(x => x.id == form.querySelector('[data-cust]').value);
  form.querySelector('[name=subclient]').innerHTML = '<option value="">Sin subcliente</option>' +
    (c ? c.subclients.map(s => `<option ${s.name === selected ? 'selected' : ''}>${esc(s.name)}</option>`).join('') : '');
}
const checked = () => {
  const ids = [...document.querySelectorAll('.chk:checked')].map(c => +c.value);
  if (!ids.length) throw new Error('Tildá al menos un producto');
  return ids;
};

/* ---------- Acciones ---------- */
// Devolver false evita redibujar la pantalla.
const ACT = {
  'req-add': async (el, form) => {
    const body = {...product(form), route: el.dataset.route}, photos = [];
    for (const f of form.querySelector('[data-new-photos]')?.files || []) photos.push(upload(await shrink(f), 'foto.jpg'));
    const r = await api('/requests', {body, photos, label: 'Faltante ' + body.description});
    if (!r.queued) toast('Faltante enviado');
  },
  'local-yes': el => api(`/requests/${el.dataset.id}/local?found=true`, {method: 'POST'}),
  'local-no': el => api(`/requests/${el.dataset.id}/local?found=false`, {method: 'POST'}),
  'role-new': () => { roleDialog(); return false; },
  'role-edit': el => { roleDialog(DATA.users.roles.find(r => r.id == el.dataset.id)); return false; },
  'role-del': el => confirm('¿Quitar este rol?') ? api('/roles/' + el.dataset.id, {method: 'DELETE'}) : false,
  'prod-more': el => { el.previousElementSibling.insertAdjacentHTML('beforeend', prodBlock(true)); DIRTY = true; return false; },
  'prod-less': el => { el.closest('[data-prod]').remove(); return false; },
  'dep-yes': el => api(`/requests/${el.dataset.id}/deposit?found=true`, {method: 'POST'}),
  'dep-no': el => api(`/requests/${el.dataset.id}/deposit?found=false`, {method: 'POST'}),
  'req-edit': el => { const r = reqById(el.dataset.id); dialog('Editar producto', prodFields(r), d => api('/requests/' + r.id, {method: 'PUT', body: product(d)})); return false; },
  'req-del': el => confirm('¿Eliminar este producto? Queda en el historial.') ? api('/requests/' + el.dataset.id, {method: 'DELETE'}) : false,
  'req-restore': el => api(`/requests/${el.dataset.id}/restore`, {method: 'POST'}),
  ask: async () => { await api('/approvals', {body: {request_ids: checked(), question: $('[name=question]').value}}); toast('Consulta enviada'); },
  'ask-one': el => api('/approvals', {body: {request_ids: [+el.dataset.id]}}),
  decide: (el, form) => api(`/requests/${el.dataset.id}/decide`, {body: {decision: el.dataset.d, quantity: parseQty(fieldsOf(form).quantity), comment: fieldsOf(form).comment}}),
  'new-supplier': async el => { await newSupplier(el.parentNode.querySelector('select')); return false; },
  'make-order': async (el) => {
    await api('/supplier-orders', {body: {request_ids: checked(), supplier_id: +el.parentNode.querySelector('select').value || null}});
    tab = 'proveedores'; toast('Pedido armado. Revisalo antes de enviarlo.');
  },
  'empty-order': el => api('/supplier-orders', {body: {supplier_id: +el.parentNode.querySelector('select').value || null}}),
  'line-add': (el, form) => api(`/supplier-orders/${el.dataset.id}/lines`, {body: product(form)}),
  unorder: el => api(`/requests/${el.dataset.id}/unorder`, {method: 'POST'}),
  other: el => {
    const l = reqById(el.dataset.id);
    dialog('Otro proveedor', `${supplierPicker(null)}<label><input type="checkbox" name="copy">Pedirlo también a este (queda en los dos pedidos)</label>
      <label><small>Cantidad para este proveedor (solo si lo pedís a los dos)</small><input name="quantity" value="${l.quantity ?? '-'}"></label>`,
      async d => {
        const f = fieldsOf(d), supplier_id = +f.supplier_id || null;
        if (f.copy) await api(`/requests/${l.id}/copy`, {body: {description: l.description, brand: l.brand, specs: l.specs, quantity: parseQty(f.quantity), supplier_id}});
        else await api(`/requests/${l.id}/move`, {body: {supplier_id}});
      });
    return false;
  },
  receive: el => {
    const l = reqById(el.dataset.id);
    dialog('Mercadería recibida', `${prodText(l)}<label><small>Cantidad que llegó (si llegó menos, el resto queda pendiente)</small><input name="quantity" inputmode="numeric" value="${l.quantity ?? ''}"></label>`,
      d => api(`/requests/${l.id}/receive`, {body: {quantity: parseQty(fieldsOf(d).quantity)}}), 'Confirmar');
    return false;
  },
  excel: async () => { await emitExcel(); return false; },
  'so-status': async el => {
    if (el.dataset.s === 'recibido' && !confirm('¿Llegó todo el pedido?')) return false;
    const r = await api(`/supplier-orders/${el.dataset.id}/status?status=${el.dataset.s}`, {method: 'POST'});
    if (el.dataset.s === 'enviado' && !r.queued) setTimeout(() => emitExcel().catch(e => toast(e.message, true)), 300);
  },
  'so-del': el => {
    dialog('Eliminar pedido', `<label><input type="checkbox" name="keep" checked>Devolver los productos a “Para pedir al proveedor”</label>`,
      d => api(`/supplier-orders/${el.dataset.id}?keep=${fieldsOf(d).keep}`, {method: 'DELETE'}), 'Eliminar');
    return false;
  },
  invoice: async (el, form) => {
    const file = form.querySelector('[type=file]').files[0];
    if (!file) throw new Error('Elegí un archivo');
    const r = await api(`/supplier-orders/${el.dataset.id}/invoices?number=${encodeURIComponent(fieldsOf(form).number)}`, {file: upload(file), label: 'Factura de proveedor'});
    if (!r.queued) toast('Factura guardada');
  },
  file: async el => { await showFile(el.dataset.name); return false; },
  'quick-create': async (el, form) => {
    const list = items(form), f = fieldsOf(form);
    if (!list.length) throw new Error('Agregá al menos un producto');
    await api('/orders', {body: {quick: true, customer_id: +f.customer_id || null, subclient: f.subclient, items: list}, label: 'Pedido en el momento'});
  },
  'order-add': (el, form) => {
    const f = fieldsOf(form.querySelector('[data-cust]').parentNode), sub = form.querySelector('[name=subclient]').value;
    if (!f.customer_id) throw new Error('Elegí un cliente');
    return api('/orders', {body: {customer_id: +f.customer_id, subclient: sub, notes: form.querySelector('[name=notes]').value.trim(), items: items(form)}, label: 'Pedido de cliente'});
  },
  'item-add': (el, form) => api(`/orders/${el.dataset.id}/items`, {body: item(form)}),
  'item-edit': el => {
    const it = DATA.corders.flatMap(o => o.items).find(i => i.id == el.dataset.id);
    dialog('Editar producto', DATA.itemInputs(it), d => api('/items/' + it.id, {method: 'PUT', body: item(d)})); return false;
  },
  'item-del': el => confirm('¿Eliminar el producto del pedido?') ? api('/items/' + el.dataset.id, {method: 'DELETE'}) : false,
  'order-del': el => confirm('¿Eliminar este pedido? Queda en el historial.') ? api('/orders/' + el.dataset.id, {method: 'DELETE'}) : false,
  'order-restore': el => api(`/orders/${el.dataset.id}/restore`, {method: 'POST'}),
  'cust-new': (el) => {
    const form = el.closest('form');
    if (!form) { custDialog(); return false; }
    // Desde un pedido: crear y dejarlo elegido, sin perder lo ya escrito.
    const name = prompt('Nombre o razón social del cliente');
    if (!name || !name.trim()) return false;
    const customer_number = prompt('N° de cliente (opcional)') || '';
    const kind = confirm('¿Es una sociedad?\nAceptar = sociedad · Cancelar = persona') ? 'sociedad' : 'persona';
    return (async () => {
      const {id} = await api('/customers', {body: {name, customer_number, kind}});
      if (!id) return false;
      DATA.custs = await api('/customers');
      const s = form.querySelector('[data-cust]');
      s.add(new Option((customer_number ? customer_number + ' · ' : '') + name, id)); s.value = id; fillSubclients(form);
      return false;
    })();
  },
  'sub-new': async el => {
    const form = el.closest('form');
    const cid = el.dataset.id || form.querySelector('[data-cust]').value;
    if (!cid) throw new Error('Primero elegí el cliente');
    const name = prompt('Nombre del subcliente');
    if (!name || !name.trim()) return false;
    await api(`/customers/${cid}/subclients`, {body: {name}});
    if (form) { DATA.custs = await api('/customers'); fillSubclients(form, name.trim()); return false; }
  },
  'sub-del': el => confirm('¿Quitar el subcliente?') ? api('/subclients/' + el.dataset.id, {method: 'DELETE'}) : false,
  'cust-edit': el => { custDialog(DATA.custs.find(c => c.id == el.dataset.id)); return false; },
  'cust-del': el => confirm('¿Eliminar el cliente?') ? api('/customers/' + el.dataset.id, {method: 'DELETE'}) : false,
  'user-new': () => { userDialog(); return false; },
  'user-edit': el => { userDialog(DATA.users.users.find(u => u.id == el.dataset.id)); return false; },
  'user-del': el => confirm('¿Quitar este usuario?') ? api('/users/' + el.dataset.id, {method: 'DELETE'}) : false,
  'save-config': async (el, form) => { const f = fieldsOf(form); await api('/settings', {method: 'PUT', body: {history_retention_days: +f.days || 0, approval_required: f.approval}}); toast('Guardado'); },
  backup: async () => {
    const r = await api('/backup', {method: 'POST'});
    dialog('Respaldo listo', `<p>${esc(r.name)} (${(r.size / 1048576).toFixed(1)} MB)</p><p><a class="btn" href="${r.url}" target="_blank">Descargar</a></p><p><small>El enlace dura 5 minutos.</small></p>`);
    return false;
  },
  restore: async (el, form) => {
    const file = form.querySelector('[type=file]').files[0];
    if (!file) throw new Error('Elegí el archivo .zip');
    if (!confirm('Se van a reemplazar TODOS los datos actuales por los de ' + file.name + '. ¿Seguir?')) return false;
    toast('Restaurando, no cierres la app…');
    await api('/restore', {file: upload(file)});
    await DB.clear('cache'); tab = 'faltantes';
    toast('Datos restaurados');
  },
  login: () => { loginScreen(); return false; },
  logout: async () => {
    if ((await pending()).length && !confirm('Hay cambios sin enviar. Se enviarán con tu usuario cuando vuelva la conexión. ¿Salir igual?')) return false;
    await api('/logout', {method: 'POST'}).catch(() => {}); await DB.clear('cache'); logoutLocal(); return false;
  },
  notifications: async () => { await Notification.requestPermission(); },
  https: () => {
    dialog('Usar sin conexión y con avisos', `<p>El navegador solo permite esto con conexión segura. Se configura una sola vez por equipo:</p>
      <p>1. <a class="btn" href="/ca.crt">Descargar el certificado del local</a></p>
      <p>2. <b>iPhone:</b> Ajustes → Perfil descargado → Instalar. Después Ajustes → General → Información → Ajustes de confianza de certificados → activarlo.<br>
      <b>PC:</b> importarlo como autoridad de certificación de confianza.</p>
      <p>3. <a class="btn" href="https://${location.hostname}:8443">Abrir la versión segura</a></p>
      <p><small>En iPhone: Compartir → Agregar a inicio, y abrí la app desde ese ícono.</small></p>`);
    return false;
  },
};

/* ---------- Pantalla ---------- */
function filter() {
  const q = SEARCH.toLowerCase();
  document.querySelectorAll('.find').forEach(c => c.hidden = q && !c.textContent.toLowerCase().includes(q));
}
let drawing = 0;
async function render() {
  const turn = ++drawing, y = scrollY;
  try {
    ME = await api('/me');
  } catch (e) {
    if (e.status === 401) { logoutLocal(false); return loginScreen(e.message); }
    $('#main').innerHTML = `<div class="card">${esc(e.message)}</div>`; return;
  }
  if (!VIEWS[tab].show()) tab = 'faltantes';
  window.PedidosAndroid?.session(TOKEN || '');
  const native = window.PedidosAndroid || window.pedidosNotify || window.webkit?.messageHandlers?.pedidos;
  const extra = native ? '' : !window.isSecureContext ? btn('https', '🔔 Avisos y modo sin conexión', '', '')
    : ('Notification' in window && Notification.permission === 'default' ? btn('notifications', '🔔 Activar notificaciones', '', '') : '');
  const ips = !ME.addresses ? '' : `<span class="ips">${ME.addresses.length ? 'Para conectarse: <b>' + ME.addresses.map(esc).join('</b> o <b>') + '</b>' : 'Sin red: conectá la computadora al Wi-Fi'}</span>`;
  $('#who').innerHTML = ips + extra + `<span>${esc(ME.name)}${ME.role ? ' · ' + esc(ME.role) : ''}</span>` +
    (ME.id ? btn('logout', 'Salir', '', '') : btn('login', 'Ingresar con usuario', '', ''));
  $('#nav').innerHTML = Object.entries(VIEWS).filter(([, v]) => v.show()).map(([k, v]) => `<button class="${k === tab ? 'on' : ''}" data-tab="${k}">${v.title}</button>`).join('');
  try {
    const v = await api('/version').then(r => r.v, () => VER);
    const html = await VIEWS[tab].html();
    if (turn !== drawing) return;
    VER = v; DIRTY = false; $('#banner').hidden = true;
    $('#main').innerHTML = (!['usuarios', 'config', 'respaldo'].includes(tab) ? `<input type="search" id="search" placeholder="Buscar…" value="${esc(SEARCH)}">` : '') + `<div id="view">${html}</div>`;
    filter(); loadThumbs(); scrollTo(0, y); netStatus();
  } catch (e) { toast(e.message, true); }
}
function logoutLocal(redraw = true) {
  TOKEN = null; store.set('token', null); window.PedidosAndroid?.session('');
  if (redraw) render();
}
function loginScreen(msg) {
  $('#who').innerHTML = ''; $('#nav').innerHTML = '';
  $('#main').innerHTML = `<form class="card" id="f-login"><h3>Ingresar</h3>${msg ? `<p><small>${esc(msg)}</small></p>` : ''}
    <input name="username" placeholder="Usuario" autocapitalize="off" autocomplete="username" required>
    <input name="password" type="password" placeholder="Clave" autocomplete="current-password" required><button class="p">Entrar</button></form>`;
  $('#f-login').onsubmit = async e => {
    e.preventDefault();
    try { TOKEN = (await api('/login', {body: fieldsOf(e.target)})).token; store.set('token', TOKEN); await render(); }
    catch (err) { toast(err.message, true); }
  };
}

document.addEventListener('click', async e => {
  const t = e.target.closest('[data-tab],[data-act]');
  if (e.target.id === 'banner') return render();
  if (e.target.id === 'net') {
    const list = await pending();
    return dialog('Cambios por enviar', list.map(o => `<div class="item">${esc(o.label)} <small>${new Date(o.order).toLocaleTimeString('es-AR')}</small></div>`).join('') || '<p>No hay cambios pendientes.</p>');
  }
  if (!t) return;
  if (t.dataset.tab) { tab = t.dataset.tab; SEARCH = ''; scrollTo(0, 0); return render(); }
  e.preventDefault();
  if (t.disabled) return;
  t.disabled = true;  // evita cargar dos veces con doble toque
  try {
    if (await ACT[t.dataset.act](t, t.closest('form,[data-form]')) !== false) {
      if ($('#dlg').open) $('#dlg').close();
      await render();
    }
  } catch (err) { toast(err.message, true); }
  t.disabled = false;
});
// Enter dentro de un formulario de la página no debe recargarla.
document.addEventListener('submit', e => { if (e.target.closest('#main')) e.preventDefault(); });
document.addEventListener('input', e => {
  if (e.target.id === 'search') { SEARCH = e.target.value; return filter(); }
  if (e.target.closest('#view')) DIRTY = true;
});
document.addEventListener('change', async e => {
  const t = e.target, d = t.dataset;
  try {
    if (d.cust !== undefined) return fillSubclients(t.closest('form'));
    if (d.photo) {
      let queued = false;
      for (const f of t.files) queued = (await api(`/requests/${d.photo}/photos`, {file: upload(await shrink(f), 'foto.jpg'), label: 'Foto'})).queued || queued;
      if (!queued) toast('Foto guardada');
    } else if (d.orderInvoice) await api(`/orders/${d.orderInvoice}/invoice`, {file: upload(t.files[0]), label: 'Factura de cliente'});
    else if (d.orderStatus) {
      if (t.value === 'entregado' && !confirm('¿Marcar como entregado? Pasa al historial.')) return render();
      await api(`/orders/${d.orderStatus}/status?status=${t.value}`, {method: 'POST'});
    } else if (d.itemStatus) await api(`/items/${d.itemStatus}/status?status=${t.value}`, {method: 'POST'});
    else if (d.orderSupplier) await api(`/supplier-orders/${d.orderSupplier}/supplier`, {method: 'PUT', body: {supplier_id: +t.value || null}});
    else return;
    await render();
  } catch (err) { toast(err.message, true); render(); }
});

/* ---------- Avisos y sincronización ---------- */
function showNotice(title, body) {
  if (window.PedidosAndroid) return;   // en Android avisa la propia app, aun cerrada
  if (ME.central && !ME.id) return;    // en la central avisa el propio servidor
  if (window.pedidosNotify) return window.pedidosNotify(title, body);
  if (window.webkit?.messageHandlers?.pedidos) return window.webkit.messageHandlers.pedidos.postMessage(JSON.stringify({title, body}));
  if (window.Notification?.permission !== 'granted') return;
  navigator.serviceWorker?.getRegistration().then(r => r ? r.showNotification(title, {body, icon: '/icon.png'}) : new Notification(title, {body})).catch(() => {});
}
async function checkNotices() {
  const key = 'notice-' + (ME.id || 'central'), last = store.get(key);
  const r = await api('/notices?after=' + (last ?? -1));
  r.notices.forEach(n => showNotice(n.title, n.body));
  store.set(key, String(r.last));
}
let syncing = false;
async function sync() {
  if (!ME || $('#f-login') || syncing) return;
  syncing = true;
  try {
    const waiting = (await pending()).length;
    if (waiting) await flushNow();
    const {v} = await api('/version');
    await checkNotices();
    netStatus();
    if (v !== VER && !document.hidden) {
      const typing = DIRTY || $('#dlg').open || document.querySelector('.chk:checked') || /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName);
      if (typing) $('#banner').hidden = false; else await render();
    }
  } catch (e) { netStatus(); }
  finally { syncing = false; }
}
if (window.isSecureContext) navigator.serviceWorker?.register('/sw.js').catch(() => {});
window.addEventListener('online', sync);
setInterval(sync, 6000);
render();
