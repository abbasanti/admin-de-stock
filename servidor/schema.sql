PRAGMA foreign_keys = ON;
-- admin: acceso total (usuarios, roles, respaldo) dentro de la red local.
CREATE TABLE IF NOT EXISTS roles (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, perms TEXT NOT NULL DEFAULT '[]',
  admin INTEGER NOT NULL DEFAULT 0, fixed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS notices (
  id INTEGER PRIMARY KEY AUTOINCREMENT, perm TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
  author INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')));
-- Cambios ya aplicados: un reenvío desde un equipo que estuvo sin conexión no se repite.
CREATE TABLE IF NOT EXISTS ops (id TEXT PRIMARY KEY, response TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL,
  pass_hash TEXT NOT NULL, perms TEXT NOT NULL DEFAULT '[]',
  admin_red INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1,
  role_id INTEGER REFERENCES roles(id));
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customers (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, customer_number TEXT UNIQUE,
  kind TEXT NOT NULL DEFAULT 'persona' CHECK (kind IN ('persona','sociedad')), phone TEXT);
CREATE TABLE IF NOT EXISTS subclients (
  id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  name TEXT NOT NULL COLLATE NOCASE, UNIQUE(customer_id, name));
CREATE TABLE IF NOT EXISTS suppliers (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, contact TEXT);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id),
  subclient TEXT, order_type TEXT NOT NULL DEFAULT 'programado' CHECK (order_type IN ('programado','al_momento')),
  status TEXT NOT NULL DEFAULT 'pendiente_armado' CHECK (status IN ('pendiente_armado','armado','entregado','anulado')),
  invoice_file TEXT, notes TEXT, created_by TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')), closed_at TEXT);
-- quantity NULL = no se sabe ("-"). missing_quantity: 0 = no falta, NULL = falta y no se sabe cuánto.
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  description TEXT NOT NULL, brand TEXT, specs TEXT, quantity INTEGER, missing_quantity INTEGER DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pendiente_guardado' CHECK (status IN ('pendiente_guardado','en_pedido','faltante_stock')));
CREATE TABLE IF NOT EXISTS supplier_orders (
  id INTEGER PRIMARY KEY, supplier_id INTEGER REFERENCES suppliers(id),
  status TEXT NOT NULL DEFAULT 'pendiente' CHECK (status IN ('pendiente','enviado','recibido','anulado')),
  notes TEXT, created_by TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')), closed_at TEXT,
  -- printed: ya salió en un Excel; asked: ya se le pidió al proveedor.
  printed INTEGER NOT NULL DEFAULT 0, asked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY, description TEXT NOT NULL, brand TEXT, specs TEXT, quantity INTEGER,
  status TEXT NOT NULL CHECK (status IN ('pendiente_local','resuelto_local','pendiente_deposito','resuelto_deposito','pendiente_proveedor','en_pedido','recibido','anulado','rechazado')),
  item_id INTEGER REFERENCES items(id) ON DELETE SET NULL,
  supplier_order_id INTEGER REFERENCES supplier_orders(id) ON DELETE SET NULL,
  approval TEXT CHECK (approval IN ('pendiente','aprobado','rechazado')),
  question TEXT, answer TEXT, answered_by TEXT, created_by TEXT, closed_by TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')), closed_at TEXT);
CREATE TABLE IF NOT EXISTS photos (id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL REFERENCES requests(id) ON DELETE CASCADE, file TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS invoices (
  id INTEGER PRIMARY KEY, supplier_order_id INTEGER NOT NULL REFERENCES supplier_orders(id) ON DELETE CASCADE,
  number TEXT, file TEXT NOT NULL, uploaded_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT OR IGNORE INTO settings VALUES ('history_retention_days','365');
INSERT OR IGNORE INTO settings VALUES ('approval_required','0');
INSERT OR IGNORE INTO customers(name,customer_number) VALUES ('Consumidor final (mostrador)','MOSTRADOR');
