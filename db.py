import json
import os
import sqlite3
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "sunny_jewelry.db"))


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT DEFAULT '',
            address TEXT DEFAULT '',
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT UNIQUE NOT NULL,
            name_th TEXT NOT NULL,
            name_en TEXT NOT NULL,
            image_url TEXT NOT NULL,
            sort_order INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            slug TEXT UNIQUE NOT NULL,
            category_id INTEGER NOT NULL,
            description TEXT NOT NULL,
            material TEXT DEFAULT '18K Champagne Gold Plated / เงินแท้ 925',
            price REAL NOT NULL,
            promo_price REAL,
            stock INTEGER NOT NULL DEFAULT 0,
            variants_json TEXT NOT NULL DEFAULT '[]',
            images_json TEXT NOT NULL DEFAULT '[]',
            is_new INTEGER DEFAULT 0,
            is_bestseller INTEGER DEFAULT 0,
            is_recommended INTEGER DEFAULT 0,
            is_promo INTEGER DEFAULT 0,
            rating_avg REAL DEFAULT 5.0,
            rating_count INTEGER DEFAULT 0,
            sold_count INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (category_id) REFERENCES categories(id)
        );

        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            user_id INTEGER,
            author_name TEXT NOT NULL,
            rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS wishlists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(user_id, product_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code TEXT UNIQUE NOT NULL,
            user_id INTEGER,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            customer_address TEXT NOT NULL,
            shipping_method TEXT NOT NULL,
            shipping_fee REAL NOT NULL DEFAULT 0,
            payment_method TEXT NOT NULL,
            promo_code TEXT DEFAULT '',
            discount_amount REAL NOT NULL DEFAULT 0,
            subtotal REAL NOT NULL,
            total REAL NOT NULL,
            slip_url TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending_verification',
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER,
            product_name TEXT NOT NULL,
            product_image TEXT NOT NULL,
            variant TEXT NOT NULL DEFAULT '',
            unit_price REAL NOT NULL,
            quantity INTEGER NOT NULL,
            line_total REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE SET NULL
        );
        """
    )

    # Seed only if empty
    if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute(
            "INSERT INTO users (name, email, phone, address, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "Sunny Owner (Admin)",
                "admin@sunnyjewelry.com",
                "089-123-4567",
                "99/18 ถนนสุขุมวิท เขตวัฒนา กรุงเทพฯ 10110",
                generate_password_hash("sunnyadmin123"),
                "admin",
                now,
            ),
        )
        cur.execute(
            "INSERT INTO users (name, email, phone, address, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "น้องซันนี่ มินิ",
                "member@sunnyjewelry.com",
                "081-987-6543",
                "123/45 ซอยอารีย์ 4 เขตพญาไท กรุงเทพฯ 10400",
                generate_password_hash("sunny1234"),
                "customer",
                now,
            ),
        )

    if cur.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
        categories = [
            ("earrings", "ต่างหู", "Earrings", "/static/images/earrings_pearl_bow.png", 1),
            ("necklaces", "สร้อยคอ", "Necklaces", "/static/images/necklace_sakura_gold.png", 2),
            ("bracelets", "สร้อยข้อมือ", "Bracelets", "/static/images/bracelet_clover_pearl.png", 3),
            ("rings", "แหวน", "Rings", "/static/images/ring_ribbon_diamond.png", 4),
            ("hair-clips", "กิ๊บติดผม & แอคเซสซอรี", "Hair & Accessories", "/static/images/hairclip_pearl_bow.png", 5),
        ]
        cur.executemany(
            "INSERT INTO categories (slug, name_th, name_en, image_url, sort_order) VALUES (?, ?, ?, ?, ?)",
            categories,
        )

    if cur.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        cat_map = {
            row["slug"]: row["id"]
            for row in cur.execute("SELECT id, slug FROM categories").fetchall()
        }
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        products = [
            (
                "ต่างหูโบว์ไข่มุกแท้ Mademoiselle Ribbon",
                "mademoiselle-ribbon-pearl-earrings",
                cat_map["earrings"],
                "ต่างหูดีไซน์โบว์ริบบิ้นสไตล์เกาหลี-ญี่ปุ่น ประดับไข่มุกน้ำจืดแท้ประกายละมุน ชุบทองแชมเปญ 18K น้ำหนักเบา ใส่สบายไม่แพ้ เหมาะทั้งวันทำงานและออกเดท",
                "เงินแท้ 925 ชุบทองแชมเปญ 18K + ไข่มุกน้ำจืด",
                890,
                690,
                24,
                json.dumps(["Champagne Gold", "Rose Pink Gold", "White Pearl"], ensure_ascii=False),
                json.dumps([
                    "/static/images/earrings_pearl_bow.png",
                    "/static/images/earrings_hoop_gold.png",
                    "/static/images/hero_banner.png"
                ]),
                1, 1, 1, 1, 4.9, 48, 132, now
            ),
            (
                "สร้อยคอซากุระประกายดาว Sakura Whisper",
                "sakura-whisper-necklace",
                cat_map["necklaces"],
                "สร้อยคอจี้ดอกซากุระขนาดมินิมอล ฝังเพชร CZ เกรดพรีเมียมเล่นแสงระยิบระยับ สายสร้อยเส้นเล็กช่วยขับผิวให้ดูสว่างละมุน",
                "เงินแท้ 925 ชุบทองคำขาว / ทองแชมเปญ 18K",
                1190,
                890,
                18,
                json.dumps(["Champagne Gold", "Pastel Rose Gold"], ensure_ascii=False),
                json.dumps([
                    "/static/images/necklace_sakura_gold.png",
                    "/static/images/hero_banner.png",
                    "/static/images/lifestyle_hand_ring.png"
                ]),
                1, 1, 1, 1, 5.0, 62, 165, now
            ),
            (
                "สร้อยข้อมือโคลเวอร์ไข่มุก Lucky Clover",
                "lucky-clover-pearl-bracelet",
                cat_map["bracelets"],
                "สร้อยข้อมือใบโคลเวอร์สี่แฉกประดับเปลือกหอยมุกแท้และชาร์มดาวเล็ก ๆ สัญลักษณ์แห่งความโชคดีและความรัก ดีไซน์หวานละมุนปรับระดับความยาวได้",
                "Titanium Steel ชุบทอง 18K ไม่ลอกไม่ดำ",
                790,
                None,
                30,
                json.dumps(["Champagne Gold", "Silver Pearl"], ensure_ascii=False),
                json.dumps([
                    "/static/images/bracelet_clover_pearl.png",
                    "/static/images/lifestyle_hand_ring.png",
                    "/static/images/hero_banner.png"
                ]),
                0, 1, 1, 0, 4.8, 39, 98, now
            ),
            (
                "แหวนโบว์เพชรละมุน Sweet Ribbon Ring",
                "sweet-ribbon-diamond-ring",
                cat_map["rings"],
                "แหวนดีไซน์โบว์ผูกน่ารักสไตล์เจ้าหญิงเกาหลี ประดับคริสตัล Micro Pavé รอบตัวเรือน สามารถปรับขนาดได้เล็กน้อย (Free Size 49-56)",
                "เงินแท้ 925 ชุบ Rose Gold 18K",
                950,
                750,
                15,
                json.dumps(["Rose Gold", "Champagne Gold", "Silver"], ensure_ascii=False),
                json.dumps([
                    "/static/images/ring_ribbon_diamond.png",
                    "/static/images/lifestyle_hand_ring.png",
                    "/static/images/hero_banner.png"
                ]),
                1, 0, 1, 1, 4.9, 27, 74, now
            ),
            (
                "กิ๊บติดผมโบว์ซาตินไข่มุก Velvet Bow Clip",
                "velvet-bow-pearl-hairclip",
                cat_map["hair-clips"],
                "กิ๊บติดผมโบว์ผ้าซาตินสีชมพูพาสเทลเนื้อนุ่ม เย็บขอบประณีตพร้อมมุกและจี้ดาวทอง ช่วยคอมพลีทลุคคุณหนูเกาหลีให้ดูหวานแพงในพริบตา",
                "ผ้าซาตินเกรดพรีเมียม + อะไหล่ชุบทองแชมเปญ",
                390,
                290,
                42,
                json.dumps(["Pastel Pink", "Cream Ivory", "Champagne Beige"], ensure_ascii=False),
                json.dumps([
                    "/static/images/hairclip_pearl_bow.png",
                    "/static/images/hero_banner.png"
                ]),
                1, 1, 0, 1, 4.9, 54, 210, now
            ),
            (
                "ต่างหูห่วงทองมินิมอล Soleil Pearl Hoop",
                "soleil-pearl-hoop-earrings",
                cat_map["earrings"],
                "ต่างหูห่วงขนาดกำลังดีดีไซน์โค้งมนหรูหรา ห้อยจี้มุกเม็ดเดี่ยวถอดออกได้ ใส่ได้ 2 สไตล์ ทั้งลุคเรียบหรูและลุคหวาน",
                "เงินแท้ 925 ชุบทอง 18K หนาพิเศษ",
                850,
                None,
                20,
                json.dumps(["Champagne Gold", "Warm Gold"], ensure_ascii=False),
                json.dumps([
                    "/static/images/earrings_hoop_gold.png",
                    "/static/images/earrings_pearl_bow.png"
                ]),
                0, 1, 1, 0, 4.8, 31, 88, now
            ),
            (
                "เซ็ตแหวนคู่ประกายแสง Sunny Glow Set",
                "sunny-glow-ring-set",
                cat_map["rings"],
                "เซ็ตแหวนซ้อน 2 วงดีไซน์มินิมอล ใส่เดี่ยวหรือใส่ซ้อนกันก็สวยโดดเด่น เหมาะเป็นของขวัญวันพิเศษพร้อมกล่องกำมะหยี่สีครีม",
                "เงินแท้ 925 ชุบทองแชมเปญ 18K",
                1290,
                990,
                12,
                json.dumps(["Champagne Gold", "Rose Gold"], ensure_ascii=False),
                json.dumps([
                    "/static/images/lifestyle_hand_ring.png",
                    "/static/images/ring_ribbon_diamond.png"
                ]),
                1, 0, 1, 1, 5.0, 19, 51, now
            ),
            (
                "กิ๊บหนีบผมดอกไม้ไข่มุก Bloom Claw Clip",
                "bloom-pearl-claw-clip",
                cat_map["hair-clips"],
                "กิ๊บหนีบผมอะคริลิกเนื้อครีมมุกตกแต่งดอกไม้และคริสตัลสีทอง หนีบแน่นไม่ดึงผม ไม่เจ็บหนังศีรษะ",
                "Acetate เกรดญี่ปุ่น + ไข่มุกเทียมพรีเมียม",
                450,
                350,
                28,
                json.dumps(["Cream Pearl", "Blush Pink"], ensure_ascii=False),
                json.dumps([
                    "/static/images/hairclip_pearl_bow.png",
                    "/static/images/earrings_pearl_bow.png"
                ]),
                0, 0, 1, 1, 4.7, 22, 67, now
            ),
        ]
        cur.executemany(
            """
            INSERT INTO products (
                name, slug, category_id, description, material, price, promo_price,
                stock, variants_json, images_json, is_new, is_bestseller,
                is_recommended, is_promo, rating_avg, rating_count, sold_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            products,
        )

    if cur.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0:
        sample_reviews = [
            (1, 2, "คุณมิ้นท์ พิมพ์ชนก", 5, "น่ารักมากเลยค่ะ ไข่มุกเล่นแสงสวยมาก ใส่แล้วหน้าดูละมุนขึ้น แพ็คเกจกล่องสีครีมผูกโบว์คือประทับใจสุด ๆ ♡", "2026-11-20 14:20:00"),
            (2, 2, "คุณใบเฟิร์น", 5, "สร้อยเส้นเล็กกำลังดีเลยค่ะ สีทองแชมเปญไม่เหลืองเกินไป ใส่ติดคอทุกวันยังไม่ลอกเลยค่ะ", "2026-11-22 10:15:00"),
            (3, None, "คุณแพรวา K.", 5, "ซื้อเป็นของขวัญให้เพื่อน เพื่อนชอบมากค่ะ งานละเอียดเหมือนแบรนด์เกาหลีเลย", "2026-11-24 18:40:00"),
            (4, None, "คุณลูกตาล", 5, "แหวนโบว์น่ารักมากกก ปรับไซส์ได้พอดีนิ้ว ใส่ออกงานคือปังค่ะ", "2026-11-26 11:05:00"),
            (5, None, "คุณเนย โชติกา", 5, "กิ๊บโบว์ผ้าซาตินสีชมพูหวานมาก หนีบแน่นไม่หลุดเลยค่ะ แนะนำเลย", "2026-11-28 16:30:00"),
        ]
        cur.executemany(
            "INSERT INTO reviews (product_id, user_id, author_name, rating, comment, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            sample_reviews,
        )

    if cur.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
        # Seed a few historical orders for realistic Admin Sales Dashboard & Member Order History
        today = datetime.now()
        orders_seed = [
            ("SN-20261130-001", 2, "น้องซันนี่ มินิ", "081-987-6543", "123/45 ซอยอารีย์ 4 เขตพญาไท กรุงเทพฯ 10400", "EMS ด่วนพิเศษ", 50, "โอนเงินผ่านธนาคาร", "SUNNY10", 69, 690, 671, "", "completed", "ห่อของขวัญด้วยนะคะ", today.strftime("%Y-%m-%d %H:%M:%S")),
            ("SN-20261129-002", 2, "น้องซันนี่ มินิ", "081-987-6543", "123/45 ซอยอารีย์ 4 เขตพญาไท กรุงเทพฯ 10400", "Flash Express", 40, "พร้อมเพย์ (PromptPay)", "", 0, 1180, 1220, "", "shipped", "", (today - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")),
            ("SN-20261125-003", None, "คุณพลอยชมพู", "086-555-1212", "88 ถนนนิมมานเหมินท์ เชียงใหม่ 50200", "จัดส่งฟรี (ครบ 1,000฿)", 0, "โอนเงินผ่านธนาคาร", "", 0, 1640, 1640, "", "completed", "", (today - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")),
            ("SN-20261015-004", None, "คุณนินิว", "082-333-4444", "45/2 ถนนพระราม 9 กรุงเทพฯ 10310", "EMS ด่วนพิเศษ", 50, "โอนเงินผ่านธนาคาร", "", 0, 990, 1040, "", "completed", "", (today - timedelta(days=45)).strftime("%Y-%m-%d %H:%M:%S")),
        ]
        for o in orders_seed:
            cur.execute(
                """
                INSERT INTO orders (
                    order_code, user_id, customer_name, customer_phone, customer_address,
                    shipping_method, shipping_fee, payment_method, promo_code, discount_amount,
                    subtotal, total, slip_url, status, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                o,
            )
            oid = cur.lastrowid
            cur.execute(
                """
                INSERT INTO order_items (
                    order_id, product_id, product_name, product_image, variant, unit_price, quantity, line_total
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (oid, 1, "ต่างหูโบว์ไข่มุกแท้ Mademoiselle Ribbon", "/static/images/earrings_pearl_bow.png", "Champagne Gold", 690, 1, 690),
            )

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("Database initialized at", DB_PATH)
