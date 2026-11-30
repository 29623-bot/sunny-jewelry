import csv
import io
import json
import os
import re
import uuid
from datetime import datetime
from functools import wraps
from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from db import BASE_DIR, DB_PATH, get_db, init_db

app = Flask(__name__)
app.secret_key = os.environ.get("SUNNY_SECRET_KEY", "sunny-jewelry-champagne-gold-2026")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB

SLIP_UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads", "slips")
PRODUCT_UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads", "products")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

ORDER_STATUS_LABELS = {
    "pending_verification": "รอตรวจสอบสลิป",
    "confirmed": "ยืนยันคำสั่งซื้อแล้ว",
    "preparing": "กำลังจัดเตรียมสินค้า",
    "shipped": "จัดส่งแล้ว",
    "completed": "สำเร็จ",
    "cancelled": "ยกเลิก",
}

SHIPPING_METHODS = {
    "EMS ด่วนพิเศษ": 50,
    "Flash Express": 40,
    "จัดส่งฟรี (ครบ 1,000฿)": 0,
}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_uploaded_file(file_storage, target_dir, url_prefix):
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_file(file_storage.filename):
        return None
    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex[:12]}_{secure_filename(file_storage.filename)}"
    if not unique_name.endswith(f".{ext}"):
        unique_name = f"{uuid.uuid4().hex[:12]}.{ext}"
    os.makedirs(target_dir, exist_ok=True)
    save_path = os.path.join(target_dir, unique_name)
    file_storage.save(save_path)
    return f"{url_prefix}/{unique_name}"


def serialize_product(row):
    d = dict(row)
    d["variants"] = json.loads(d.pop("variants_json", "[]") or "[]")
    d["images"] = json.loads(d.pop("images_json", "[]") or "[]")
    d["effective_price"] = d["promo_price"] if d["promo_price"] and d["promo_price"] < d["price"] else d["price"]
    return d


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    conn = get_db()
    user = conn.execute(
        "SELECT id, name, email, phone, address, role, created_at FROM users WHERE id = ?",
        (uid,),
    ).fetchone()
    conn.close()
    return dict(user) if user else None


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"error": "กรุณาเข้าสู่ระบบก่อนดำเนินการ"}), 401
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user["role"] != "admin":
            return jsonify({"error": "สำหรับผู้ดูแลระบบร้านเท่านั้น"}), 403
        return fn(*args, **kwargs)
    return wrapper


@app.context_processor
def inject_globals():
    conn = get_db()
    categories = [
        dict(r)
        for r in conn.execute("SELECT * FROM categories ORDER BY sort_order ASC").fetchall()
    ]
    user = current_user()
    wishlist_ids = []
    if user:
        wishlist_ids = [
            r["product_id"]
            for r in conn.execute(
                "SELECT product_id FROM wishlists WHERE user_id = ?", (user["id"],)
            ).fetchall()
        ]
    conn.close()
    return {
        "categories": categories,
        "current_user": user,
        "wishlist_ids": wishlist_ids,
        "order_status_labels": ORDER_STATUS_LABELS,
    }


# ==================== PAGE ROUTES ====================

@app.route("/")
def index():
    conn = get_db()
    recommended = [
        serialize_product(r)
        for r in conn.execute(
            "SELECT p.*, c.name_th AS category_name, c.slug AS category_slug FROM products p JOIN categories c ON p.category_id = c.id WHERE p.is_recommended = 1 ORDER BY p.sold_count DESC LIMIT 4"
        ).fetchall()
    ]
    bestsellers = [
        serialize_product(r)
        for r in conn.execute(
            "SELECT p.*, c.name_th AS category_name, c.slug AS category_slug FROM products p JOIN categories c ON p.category_id = c.id WHERE p.is_bestseller = 1 ORDER BY p.sold_count DESC LIMIT 4"
        ).fetchall()
    ]
    new_arrivals = [
        serialize_product(r)
        for r in conn.execute(
            "SELECT p.*, c.name_th AS category_name, c.slug AS category_slug FROM products p JOIN categories c ON p.category_id = c.id WHERE p.is_new = 1 ORDER BY p.id DESC LIMIT 4"
        ).fetchall()
    ]
    promos = [
        serialize_product(r)
        for r in conn.execute(
            "SELECT p.*, c.name_th AS category_name, c.slug AS category_slug FROM products p JOIN categories c ON p.category_id = c.id WHERE p.is_promo = 1 AND p.promo_price IS NOT NULL ORDER BY p.id DESC LIMIT 4"
        ).fetchall()
    ]
    reviews = [
        dict(r)
        for r in conn.execute(
            """
            SELECT r.*, p.name AS product_name, p.slug AS product_slug
            FROM reviews r
            JOIN products p ON r.product_id = p.id
            ORDER BY r.id DESC LIMIT 6
            """
        ).fetchall()
    ]
    conn.close()
    return render_template(
        "index.html",
        recommended=recommended,
        bestsellers=bestsellers,
        new_arrivals=new_arrivals,
        promos=promos,
        reviews=reviews,
    )


@app.route("/products")
def products_page():
    return render_template("products.html")


@app.route("/product/<slug>")
def product_detail_page(slug):
    conn = get_db()
    row = conn.execute(
        "SELECT p.*, c.name_th AS category_name, c.slug AS category_slug FROM products p JOIN categories c ON p.category_id = c.id WHERE p.slug = ?",
        (slug,),
    ).fetchone()
    if not row:
        conn.close()
        return redirect(url_for("products_page"))
    product = serialize_product(row)
    reviews = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM reviews WHERE product_id = ? ORDER BY id DESC",
            (product["id"],),
        ).fetchall()
    ]
    related = [
        serialize_product(r)
        for r in conn.execute(
            "SELECT p.*, c.name_th AS category_name, c.slug AS category_slug FROM products p JOIN categories c ON p.category_id = c.id WHERE p.id != ? ORDER BY (p.category_id = ?) DESC, p.sold_count DESC LIMIT 4",
            (product["id"], product["category_id"]),
        ).fetchall()
    ]
    conn.close()
    return render_template(
        "product_detail.html",
        product=product,
        reviews=reviews,
        related=related,
    )


@app.route("/cart")
def cart_page():
    return render_template("cart.html")


@app.route("/member")
def member_page():
    return render_template("member.html")


@app.route("/admin")
def admin_page():
    return render_template("admin.html")


@app.route("/contact")
def contact_page():
    return render_template("contact.html")


# ==================== PUBLIC API ====================

@app.route("/api/products")
def api_products():
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    tag = (request.args.get("tag") or "").strip()
    min_price = request.args.get("min_price", type=float)
    max_price = request.args.get("max_price", type=float)
    sort = request.args.get("sort", "popular")

    sql = """
        SELECT p.*, c.name_th AS category_name, c.slug AS category_slug
        FROM products p
        JOIN categories c ON p.category_id = c.id
        WHERE 1=1
    """
    params = []

    if q:
        sql += " AND (p.name LIKE ? OR p.description LIKE ? OR c.name_th LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like])

    if category and category != "all":
        sql += " AND c.slug = ?"
        params.append(category)

    if tag == "bestseller":
        sql += " AND p.is_bestseller = 1"
    elif tag == "new":
        sql += " AND p.is_new = 1"
    elif tag == "promo":
        sql += " AND p.is_promo = 1 AND p.promo_price IS NOT NULL"
    elif tag == "recommended":
        sql += " AND p.is_recommended = 1"

    if min_price is not None:
        sql += " AND COALESCE(p.promo_price, p.price) >= ?"
        params.append(min_price)

    if max_price is not None:
        sql += " AND COALESCE(p.promo_price, p.price) <= ?"
        params.append(max_price)

    if sort == "price_asc":
        sql += " ORDER BY COALESCE(p.promo_price, p.price) ASC"
    elif sort == "price_desc":
        sql += " ORDER BY COALESCE(p.promo_price, p.price) DESC"
    elif sort == "newest":
        sql += " ORDER BY p.id DESC"
    elif sort == "rating":
        sql += " ORDER BY p.rating_avg DESC, p.rating_count DESC"
    else:
        sql += " ORDER BY p.sold_count DESC, p.id DESC"

    conn = get_db()
    rows = [serialize_product(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()
    return jsonify({"products": rows})


@app.route("/api/products/<int:product_id>/reviews", methods=["POST"])
def api_add_review(product_id):
    data = request.get_json(silent=True) or {}
    author_name = (data.get("author_name") or "").strip()
    comment = (data.get("comment") or "").strip()
    rating = int(data.get("rating") or 5)

    user = current_user()
    if user and not author_name:
        author_name = user["name"]

    if not author_name or not comment:
        return jsonify({"error": "กรุณากรอกชื่อและความคิดเห็น"}), 400
    rating = max(1, min(5, rating))

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    conn.execute(
        "INSERT INTO reviews (product_id, user_id, author_name, rating, comment, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (product_id, user["id"] if user else None, author_name, rating, comment, now),
    )
    stats = conn.execute(
        "SELECT AVG(rating) AS avg_r, COUNT(*) AS cnt FROM reviews WHERE product_id = ?",
        (product_id,),
    ).fetchone()
    conn.execute(
        "UPDATE products SET rating_avg = ?, rating_count = ? WHERE id = ?",
        (round(stats["avg_r"] or 5.0, 1), stats["cnt"], product_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "ขอบคุณสำหรับรีวิวค่ะ ♡"})


# ==================== AUTH & MEMBER API ====================

@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    phone = (data.get("phone") or "").strip()
    address = (data.get("address") or "").strip()
    password = data.get("password") or ""

    if not name or not email or len(password) < 6:
        return jsonify({"error": "กรุณากรอกชื่อ อีเมล และรหัสผ่านอย่างน้อย 6 ตัวอักษร"}), 400

    conn = get_db()
    existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if existing:
        conn.close()
        return jsonify({"error": "อีเมลนี้ถูกใช้งานแล้ว"}), 400

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.execute(
        "INSERT INTO users (name, email, phone, address, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?, 'customer', ?)",
        (name, email, phone, address, generate_password_hash(password), now),
    )
    conn.commit()
    session["user_id"] = cur.lastrowid
    user = dict(
        conn.execute(
            "SELECT id, name, email, phone, address, role, created_at FROM users WHERE id = ?",
            (cur.lastrowid,),
        ).fetchone()
    )
    conn.close()
    return jsonify({"user": user, "message": "สมัครสมาชิกสำเร็จ ยินดีต้อนรับสู่ Sunny Jewelry ♡"})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()

    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify({"error": "อีเมลหรือรหัสผ่านไม่ถูกต้อง"}), 401

    session["user_id"] = row["id"]
    user = {k: row[k] for k in ("id", "name", "email", "phone", "address", "role", "created_at")}
    return jsonify({"user": user, "message": "เข้าสู่ระบบสำเร็จ ♡"})


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.pop("user_id", None)
    return jsonify({"message": "ออกจากระบบเรียบร้อยแล้ว"})


@app.route("/api/auth/me")
def api_me():
    user = current_user()
    return jsonify({"user": user})


@app.route("/api/auth/profile", methods=["PUT"])
@login_required
def api_update_profile():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    address = (data.get("address") or "").strip()
    if not name:
        return jsonify({"error": "กรุณากรอกชื่อ-นามสกุล"}), 400

    conn = get_db()
    conn.execute(
        "UPDATE users SET name = ?, phone = ?, address = ? WHERE id = ?",
        (name, phone, address, session["user_id"]),
    )
    conn.commit()
    conn.close()
    return jsonify({"user": current_user(), "message": "อัปเดตข้อมูลส่วนตัวเรียบร้อยแล้ว ♡"})


@app.route("/api/auth/change-password", methods=["POST"])
@login_required
def api_change_password():
    data = request.get_json(silent=True) or {}
    old_pw = data.get("old_password") or ""
    new_pw = data.get("new_password") or ""
    if len(new_pw) < 6:
        return jsonify({"error": "รหัสผ่านใหม่ต้องมีอย่างน้อย 6 ตัวอักษร"}), 400

    conn = get_db()
    row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    if not row or not check_password_hash(row["password_hash"], old_pw):
        conn.close()
        return jsonify({"error": "รหัสผ่านเดิมไม่ถูกต้อง"}), 400

    conn.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (generate_password_hash(new_pw), session["user_id"]),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "เปลี่ยนรหัสผ่านเรียบร้อยแล้ว ♡"})


# ==================== WISHLIST API ====================

@app.route("/api/wishlist")
@login_required
def api_wishlist_list():
    conn = get_db()
    rows = [
        serialize_product(r)
        for r in conn.execute(
            """
            SELECT p.*, c.name_th AS category_name, c.slug AS category_slug
            FROM wishlists w
            JOIN products p ON w.product_id = p.id
            JOIN categories c ON p.category_id = c.id
            WHERE w.user_id = ?
            ORDER BY w.id DESC
            """,
            (session["user_id"],),
        ).fetchall()
    ]
    conn.close()
    return jsonify({"products": rows})


@app.route("/api/wishlist/toggle", methods=["POST"])
@login_required
def api_wishlist_toggle():
    data = request.get_json(silent=True) or {}
    product_id = data.get("product_id")
    if not product_id:
        return jsonify({"error": "ไม่พบรหัสสินค้า"}), 400

    conn = get_db()
    uid = session["user_id"]
    exists = conn.execute(
        "SELECT id FROM wishlists WHERE user_id = ? AND product_id = ?",
        (uid, product_id),
    ).fetchone()
    if exists:
        conn.execute("DELETE FROM wishlists WHERE id = ?", (exists["id"],))
        liked = False
    else:
        conn.execute(
            "INSERT INTO wishlists (user_id, product_id, created_at) VALUES (?, ?, ?)",
            (uid, product_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        liked = True
    conn.commit()
    conn.close()
    return jsonify({"liked": liked})


# ==================== ORDERS & CHECKOUT API ====================

@app.route("/api/orders", methods=["POST"])
def api_create_order():
    customer_name = (request.form.get("customer_name") or "").strip()
    customer_phone = (request.form.get("customer_phone") or "").strip()
    customer_address = (request.form.get("customer_address") or "").strip()
    shipping_method = (request.form.get("shipping_method") or "EMS ด่วนพิเศษ").strip()
    payment_method = (request.form.get("payment_method") or "โอนเงินผ่านธนาคาร").strip()
    promo_code = (request.form.get("promo_code") or "").strip().upper()
    note = (request.form.get("note") or "").strip()
    items_raw = request.form.get("items") or "[]"

    try:
        items = json.loads(items_raw)
    except json.JSONDecodeError:
        return jsonify({"error": "ข้อมูลสินค้าในตะกร้าไม่ถูกต้อง"}), 400

    if not customer_name or not customer_phone or not customer_address:
        return jsonify({"error": "กรุณากรอกชื่อ เบอร์โทรศัพท์ และที่อยู่จัดส่งให้ครบถ้วน"}), 400
    if not re.match(r"^[0-9\-\s+]{9,15}$", customer_phone):
        return jsonify({"error": "รูปแบบเบอร์โทรศัพท์ไม่ถูกต้อง"}), 400
    if not items:
        return jsonify({"error": "ตะกร้าสินค้าว่างเปล่า"}), 400

    slip_file = request.files.get("slip")
    slip_url = save_uploaded_file(slip_file, SLIP_UPLOAD_DIR, "/static/uploads/slips") or ""

    if payment_method in ("โอนเงินผ่านธนาคาร", "พร้อมเพย์ (PromptPay)") and not slip_url:
        return jsonify({"error": "กรุณาแนบสลิปการโอนเงินก่อนยืนยันคำสั่งซื้อ"}), 400

    conn = get_db()
    subtotal = 0.0
    verified_items = []

    for item in items:
        pid = int(item.get("id", 0))
        qty = max(1, int(item.get("quantity", 1)))
        variant = (item.get("variant") or "").strip()
        p_row = conn.execute("SELECT * FROM products WHERE id = ?", (pid,)).fetchone()
        if not p_row:
            conn.close()
            return jsonify({"error": "ไม่พบสินค้าบางรายการในระบบ"}), 400
        if p_row["stock"] < qty:
            conn.close()
            return jsonify({"error": f"สินค้า {p_row['name']} คงเหลือไม่เพียงพอ (เหลือ {p_row['stock']} ชิ้น)"}), 400

        prod = serialize_product(p_row)
        unit_price = prod["effective_price"]
        line_total = unit_price * qty
        subtotal += line_total
        verified_items.append({
            "product_id": prod["id"],
            "product_name": prod["name"],
            "product_image": prod["images"][0] if prod["images"] else "/static/images/earrings_pearl_bow.png",
            "variant": variant,
            "unit_price": unit_price,
            "quantity": qty,
            "line_total": line_total,
        })

    # Promo code: SUNNY10 -> 10% off
    discount_amount = round(subtotal * 0.10, 2) if promo_code == "SUNNY10" else 0.0
    if subtotal >= 1000:
        shipping_fee = 0.0
        if shipping_method not in SHIPPING_METHODS:
            shipping_method = "จัดส่งฟรี (ครบ 1,000฿)"
    else:
        shipping_fee = float(SHIPPING_METHODS.get(shipping_method, 50))
        if shipping_method == "จัดส่งฟรี (ครบ 1,000฿)":
            shipping_fee = 50.0

    total = max(0.0, subtotal - discount_amount + shipping_fee)
    now = datetime.now()
    order_code = f"SN-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    user = current_user()

    cur = conn.execute(
        """
        INSERT INTO orders (
            order_code, user_id, customer_name, customer_phone, customer_address,
            shipping_method, shipping_fee, payment_method, promo_code, discount_amount,
            subtotal, total, slip_url, status, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_verification', ?, ?)
        """,
        (
            order_code,
            user["id"] if user else None,
            customer_name,
            customer_phone,
            customer_address,
            shipping_method,
            shipping_fee,
            payment_method,
            promo_code,
            discount_amount,
            subtotal,
            total,
            slip_url,
            note,
            now.strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    order_id = cur.lastrowid

    for vi in verified_items:
        conn.execute(
            """
            INSERT INTO order_items (
                order_id, product_id, product_name, product_image, variant, unit_price, quantity, line_total
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                vi["product_id"],
                vi["product_name"],
                vi["product_image"],
                vi["variant"],
                vi["unit_price"],
                vi["quantity"],
                vi["line_total"],
            ),
        )
        conn.execute(
            "UPDATE products SET stock = stock - ?, sold_count = sold_count + ? WHERE id = ?",
            (vi["quantity"], vi["quantity"], vi["product_id"]),
        )

    conn.commit()
    conn.close()
    return jsonify({
        "order_code": order_code,
        "total": total,
        "status": "pending_verification",
        "status_label": ORDER_STATUS_LABELS["pending_verification"],
        "message": "สั่งซื้อสินค้าสำเร็จ! ร้านกำลังตรวจสอบสลิปและจัดเตรียมสินค้าให้คุณค่ะ ♡",
    })


@app.route("/api/orders/my")
@login_required
def api_my_orders():
    conn = get_db()
    orders = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC",
            (session["user_id"],),
        ).fetchall()
    ]
    for o in orders:
        o["status_label"] = ORDER_STATUS_LABELS.get(o["status"], o["status"])
        o["items"] = [
            dict(i)
            for i in conn.execute(
                "SELECT * FROM order_items WHERE order_id = ?", (o["id"],)
            ).fetchall()
        ]
    conn.close()
    return jsonify({"orders": orders})


@app.route("/api/orders/track")
def api_track_order():
    code = (request.args.get("code") or "").strip().upper()
    if not code:
        return jsonify({"error": "กรุณาระบุเลขที่คำสั่งซื้อ"}), 400
    conn = get_db()
    row = conn.execute("SELECT * FROM orders WHERE order_code = ?", (code,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "ไม่พบคำสั่งซื้อนี้ในระบบ"}), 404
    order = dict(row)
    order["status_label"] = ORDER_STATUS_LABELS.get(order["status"], order["status"])
    order["items"] = [
        dict(i)
        for i in conn.execute(
            "SELECT * FROM order_items WHERE order_id = ?", (order["id"],)
        ).fetchall()
    ]
    conn.close()
    return jsonify({"order": order})


@app.route("/api/orders/<int:order_id>/cancel", methods=["POST"])
@login_required
def api_cancel_my_order(order_id):
    conn = get_db()
    order = conn.execute(
        "SELECT * FROM orders WHERE id = ? AND user_id = ?",
        (order_id, session["user_id"]),
    ).fetchone()
    if not order:
        conn.close()
        return jsonify({"error": "ไม่พบคำสั่งซื้อนี้"}), 404
    if order["status"] != "pending_verification":
        conn.close()
        return jsonify({"error": "ไม่สามารถยกเลิกคำสั่งซื้อที่ยืนยันหรือจัดส่งแล้วได้"}), 400

    items = conn.execute("SELECT product_id, quantity FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
    for it in items:
        if it["product_id"]:
            conn.execute(
                "UPDATE products SET stock = stock + ?, sold_count = MAX(0, sold_count - ?) WHERE id = ?",
                (it["quantity"], it["quantity"], it["product_id"]),
            )
    conn.execute("UPDATE orders SET status = 'cancelled' WHERE id = ?", (order_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "ยกเลิกคำสั่งซื้อเรียบร้อยแล้ว"})


# ==================== ADMIN API ====================

@app.route("/api/admin/overview")
@admin_required
def api_admin_overview():
    conn = get_db()
    today_str = datetime.now().strftime("%Y-%m-%d")
    month_str = datetime.now().strftime("%Y-%m")
    year_str = datetime.now().strftime("%Y")

    daily_sales = conn.execute(
        "SELECT COALESCE(SUM(total), 0) AS s, COUNT(*) AS c FROM orders WHERE status != 'cancelled' AND substr(created_at, 1, 10) = ?",
        (today_str,),
    ).fetchone()
    monthly_sales = conn.execute(
        "SELECT COALESCE(SUM(total), 0) AS s, COUNT(*) AS c FROM orders WHERE status != 'cancelled' AND substr(created_at, 1, 7) = ?",
        (month_str,),
    ).fetchone()
    yearly_sales = conn.execute(
        "SELECT COALESCE(SUM(total), 0) AS s, COUNT(*) AS c FROM orders WHERE status != 'cancelled' AND substr(created_at, 1, 4) = ?",
        (year_str,),
    ).fetchone()
    low_stock = conn.execute("SELECT COUNT(*) FROM products WHERE stock <= 5").fetchone()[0]
    pending_orders = conn.execute("SELECT COUNT(*) FROM orders WHERE status = 'pending_verification'").fetchone()[0]
    total_customers = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'customer'").fetchone()[0]

    monthly_series = [
        dict(r)
        for r in conn.execute(
            """
            SELECT substr(created_at, 1, 7) AS month, SUM(total) AS revenue, COUNT(*) AS orders_count
            FROM orders
            WHERE status != 'cancelled'
            GROUP BY substr(created_at, 1, 7)
            ORDER BY month ASC
            """
        ).fetchall()
    ]

    conn.close()
    return jsonify({
        "daily": {"revenue": daily_sales["s"], "orders": daily_sales["c"]},
        "monthly": {"revenue": monthly_sales["s"], "orders": monthly_sales["c"]},
        "yearly": {"revenue": yearly_sales["s"], "orders": yearly_sales["c"]},
        "low_stock": low_stock,
        "pending_orders": pending_orders,
        "total_customers": total_customers,
        "monthly_series": monthly_series,
    })


@app.route("/api/admin/products", methods=["GET", "POST"])
@admin_required
def api_admin_products():
    conn = get_db()
    if request.method == "GET":
        rows = [
            serialize_product(r)
            for r in conn.execute(
                "SELECT p.*, c.name_th AS category_name FROM products p JOIN categories c ON p.category_id = c.id ORDER BY p.id DESC"
            ).fetchall()
        ]
        conn.close()
        return jsonify({"products": rows})

    name = (request.form.get("name") or "").strip()
    category_id = request.form.get("category_id", type=int)
    description = (request.form.get("description") or "").strip()
    material = (request.form.get("material") or "เงินแท้ 925 ชุบทอง 18K").strip()
    price = request.form.get("price", type=float)
    promo_price = request.form.get("promo_price", type=float)
    stock = request.form.get("stock", type=int) or 0
    variants_text = (request.form.get("variants") or "Champagne Gold, Rose Gold").strip()
    is_new = 1 if request.form.get("is_new") == "true" else 0
    is_bestseller = 1 if request.form.get("is_bestseller") == "true" else 0
    is_recommended = 1 if request.form.get("is_recommended") == "true" else 0
    is_promo = 1 if promo_price and promo_price > 0 else 0

    if not name or not category_id or not price:
        conn.close()
        return jsonify({"error": "กรุณากรอกชื่อสินค้า หมวดหมู่ และราคาให้ครบถ้วน"}), 400

    image_file = request.files.get("image")
    uploaded_url = save_uploaded_file(image_file, PRODUCT_UPLOAD_DIR, "/static/uploads/products")
    images = [uploaded_url] if uploaded_url else ["/static/images/earrings_pearl_bow.png"]
    variants = [v.strip() for v in variants_text.split(",") if v.strip()]
    slug = f"sunny-{uuid.uuid4().hex[:8]}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn.execute(
        """
        INSERT INTO products (
            name, slug, category_id, description, material, price, promo_price,
            stock, variants_json, images_json, is_new, is_bestseller,
            is_recommended, is_promo, rating_avg, rating_count, sold_count, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 5.0, 0, 0, ?)
        """,
        (
            name, slug, category_id, description or name, material, price,
            promo_price if promo_price and promo_price > 0 else None,
            stock, json.dumps(variants, ensure_ascii=False), json.dumps(images),
            is_new, is_bestseller, is_recommended, is_promo, now
        ),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "เพิ่มสินค้าใหม่เรียบร้อยแล้ว ♡"})


@app.route("/api/admin/products/<int:product_id>", methods=["PUT", "DELETE"])
@admin_required
def api_admin_product_item(product_id):
    conn = get_db()
    if request.method == "DELETE":
        conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.commit()
        conn.close()
        return jsonify({"message": "ลบสินค้าเรียบร้อยแล้ว"})

    data = request.get_json(silent=True) or {}
    existing = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if not existing:
        conn.close()
        return jsonify({"error": "ไม่พบสินค้า"}), 404

    name = (data.get("name") or existing["name"]).strip()
    price = float(data.get("price", existing["price"]))
    promo_price = data.get("promo_price")
    promo_price = float(promo_price) if promo_price not in (None, "", 0, "0") else None
    stock = int(data.get("stock", existing["stock"]))
    is_new = int(bool(data.get("is_new", existing["is_new"])))
    is_bestseller = int(bool(data.get("is_bestseller", existing["is_bestseller"])))
    is_promo = 1 if promo_price and promo_price < price else 0

    conn.execute(
        """
        UPDATE products
        SET name = ?, price = ?, promo_price = ?, stock = ?, is_new = ?, is_bestseller = ?, is_promo = ?
        WHERE id = ?
        """,
        (name, price, promo_price, stock, is_new, is_bestseller, is_promo, product_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "อัปเดตข้อมูลสินค้าเรียบร้อยแล้ว ♡"})


@app.route("/api/admin/orders")
@admin_required
def api_admin_orders():
    conn = get_db()
    orders = [
        dict(r)
        for r in conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    ]
    for o in orders:
        o["status_label"] = ORDER_STATUS_LABELS.get(o["status"], o["status"])
        o["items"] = [
            dict(i)
            for i in conn.execute(
                "SELECT * FROM order_items WHERE order_id = ?", (o["id"],)
            ).fetchall()
        ]
    conn.close()
    return jsonify({"orders": orders})


@app.route("/api/admin/orders/<int:order_id>/status", methods=["PATCH"])
@admin_required
def api_admin_order_status(order_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    if status not in ORDER_STATUS_LABELS:
        return jsonify({"error": "สถานะไม่ถูกต้อง"}), 400
    conn = get_db()
    conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    conn.commit()
    conn.close()
    return jsonify({"message": "อัปเดตสถานะคำสั่งซื้อเรียบร้อยแล้ว"})


@app.route("/api/admin/customers")
@admin_required
def api_admin_customers():
    conn = get_db()
    rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT u.id, u.name, u.email, u.phone, u.address, u.created_at,
                   COUNT(o.id) AS orders_count, COALESCE(SUM(o.total), 0) AS total_spent
            FROM users u
            LEFT JOIN orders o ON u.id = o.user_id AND o.status != 'cancelled'
            WHERE u.role = 'customer'
            GROUP BY u.id
            ORDER BY u.id DESC
            """
        ).fetchall()
    ]
    conn.close()
    return jsonify({"customers": rows})


@app.route("/api/admin/orders/export")
@admin_required
def api_admin_export_orders():
    conn = get_db()
    orders = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    conn.close()

    output = io.StringIO()
    output.write("\ufeff")  # UTF-8 BOM for Excel Thai support
    writer = csv.writer(output)
    writer.writerow(["Order Code", "Date", "Customer", "Phone", "Address", "Shipping", "Payment", "Subtotal", "Discount", "Shipping Fee", "Total", "Status"])
    for o in orders:
        writer.writerow([
            o["order_code"], o["created_at"], o["customer_name"], o["customer_phone"],
            o["customer_address"], o["shipping_method"], o["payment_method"],
            o["subtotal"], o["discount_amount"], o["shipping_fee"], o["total"],
            ORDER_STATUS_LABELS.get(o["status"], o["status"]),
        ])
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=sunny-jewelry-orders.csv"},
    )


@app.route("/api/admin/db-backup")
@admin_required
def api_admin_db_backup():
    if not os.path.exists(DB_PATH):
        return jsonify({"error": "ไม่พบไฟล์ฐานข้อมูล"}), 404
    return send_file(DB_PATH, as_attachment=True, download_name="sunny_jewelry_backup.db")


# Ensure DB tables and seed data exist on WSGI startup (gunicorn / waitress)
init_db()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    app.run(host="0.0.0.0", port=port, debug=False)
