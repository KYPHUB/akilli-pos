-- Akıllı POS - SQLite veritabanı şeması (v1.3)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    full_name     TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    salt          TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('yonetici', 'kasiyer')),
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until  TEXT,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS products (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    barcode        TEXT UNIQUE,                 -- barkodsuz ürünlerde NULL
    name           TEXT    NOT NULL,
    category_id    INTEGER REFERENCES categories(id),
    unit           TEXT    NOT NULL DEFAULT 'adet' CHECK (unit IN ('adet', 'kg')),
    purchase_price REAL    NOT NULL DEFAULT 0 CHECK (purchase_price >= 0),
    sale_price     REAL    NOT NULL CHECK (sale_price >= 0),
    stock_qty      REAL    NOT NULL DEFAULT 0,
    min_stock      REAL    NOT NULL DEFAULT 0,
    lead_time_days INTEGER NOT NULL DEFAULT 3,
    vision_label   TEXT UNIQUE,                 -- görüntü modelindeki sınıf adı
    image_path     TEXT,                        -- kullanıcının eklediği ürün fotoğrafı
    is_active      INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS customers (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    phone      TEXT,
    address    TEXT,
    credit_limit REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS sales (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    user_id      INTEGER REFERENCES users(id),
    customer_id  INTEGER REFERENCES customers(id),
    payment_type TEXT    NOT NULL CHECK (payment_type IN ('nakit', 'kart', 'veresiye')),
    total        REAL    NOT NULL CHECK (total >= 0)
);

CREATE TABLE IF NOT EXISTS sale_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id    INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    qty        REAL    NOT NULL CHECK (qty > 0),
    unit_price REAL    NOT NULL,
    line_total REAL    NOT NULL,
    source     TEXT    NOT NULL DEFAULT 'manuel' CHECK (source IN ('barkod', 'kamera', 'manuel')),
    discount   REAL    NOT NULL DEFAULT 0 CHECK (discount >= 0)   -- son kullanma tarihi indirimi (line_total'a yansımıştır)
);

-- Son kullanma tarihi (SKT) bilinen stok partileri. Partiler toplamı ürün stoğunu geçmez; kalan stok tarihsizdir.
CREATE TABLE IF NOT EXISTS batches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id  INTEGER NOT NULL REFERENCES products(id),
    qty         REAL    NOT NULL CHECK (qty >= 0),
    expiry_date TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_movements (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    qty_change REAL    NOT NULL,
    type       TEXT    NOT NULL CHECK (type IN ('satis', 'alis', 'duzeltme')),
    ref_id     INTEGER,
    created_at TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Cari hesap hareketleri: borç (+), tahsilat (-)
CREATE TABLE IF NOT EXISTS account_movements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    type        TEXT    NOT NULL CHECK (type IN ('borc', 'tahsilat')),
    amount      REAL    NOT NULL CHECK (amount > 0),
    description TEXT,
    source      TEXT    NOT NULL DEFAULT 'manuel' CHECK (source IN ('manuel', 'sesli', 'satis')),
    sale_id     INTEGER REFERENCES sales(id),
    user_id     INTEGER REFERENCES users(id),
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS voice_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    transcript  TEXT NOT NULL,
    parsed_json TEXT,
    confirmed   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER,
    action     TEXT NOT NULL,
    detail     TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE VIEW IF NOT EXISTS customer_balances AS
SELECT c.id, c.name, c.phone, c.credit_limit,
       ROUND(COALESCE(SUM(CASE WHEN m.type = 'borc' THEN m.amount ELSE -m.amount END), 0), 2) AS balance
FROM customers c
LEFT JOIN account_movements m ON m.customer_id = c.id
GROUP BY c.id;

CREATE INDEX IF NOT EXISTS idx_sales_date        ON sales(created_at);
CREATE INDEX IF NOT EXISTS idx_items_product     ON sale_items(product_id);
CREATE INDEX IF NOT EXISTS idx_items_sale        ON sale_items(sale_id);
CREATE INDEX IF NOT EXISTS idx_account_customer  ON account_movements(customer_id);
CREATE INDEX IF NOT EXISTS idx_batches_expiry    ON batches(expiry_date);
CREATE INDEX IF NOT EXISTS idx_stockmov_product  ON stock_movements(product_id);
