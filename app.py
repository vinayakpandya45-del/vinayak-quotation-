
import os
import json
import uuid
import base64

from pathlib import Path
from functools import wraps
from datetime import datetime

import psycopg2
from psycopg2.extras import Json

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    abort,
    make_response,
    jsonify
)

from gallery_routes import setup_gallery
from invitation_routes import setup_invitations


# =====================================================
# FLASK CONFIGURATION
# =====================================================

ROOT = Path(__file__).parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)

DB = DATA / "store.json"
DATABASE_URL = os.environ.get("DATABASE_URL")

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "change-this-secret-key"
)

app.config["MAX_CONTENT_LENGTH"] = 105 * 1024 * 1024


# =====================================================
# DATABASE
# =====================================================

def get_connection():

    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured.")

    database_url = DATABASE_URL.replace(
        "postgres://",
        "postgresql://",
        1
    )

    return psycopg2.connect(database_url)


def default_db():

    return {
        "quotes": [],
        "invoices": [],
        "packages": [],
        "addons": [],
        "bookings": [],
        "galleries": [],
        "invitations": [],
        "settings": {
            "studio": "VINAYAK PHOTOGRAPHY",
            "tagline": "The Wedding Storyteller",
            "phone": "",
            "email": "",
            "address": "",
            "gst": "",
            "logo": "/static/logo.png",
            "terms": "Thank you for choosing VINAYAK PHOTOGRAPHY."
        }
    }


def ensure_database():

    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS app_data (
                    id INTEGER PRIMARY KEY,
                    data JSONB NOT NULL
                )
            """)

        conn.commit()

    finally:
        conn.close()


def load():

    ensure_database()
    conn = get_connection()

    try:
        with conn.cursor() as cur:

            cur.execute(
                "SELECT data FROM app_data WHERE id = 1"
            )

            row = cur.fetchone()

            if row:
                data = row[0]

            else:
                data = default_db()

                if DB.exists():
                    try:
                        with open(DB, "r", encoding="utf-8") as file:
                            data = json.load(file)
                    except Exception:
                        data = default_db()

                defaults = default_db()

                for key, value in defaults.items():
                    data.setdefault(key, value)

                for key, value in defaults["settings"].items():
                    data["settings"].setdefault(key, value)

                cur.execute("""
                    INSERT INTO app_data (id, data)
                    VALUES (1, %s)
                """, (Json(data),))

                conn.commit()

        defaults = default_db()

        for key, value in defaults.items():
            data.setdefault(key, value)

        for key, value in defaults["settings"].items():
            data["settings"].setdefault(key, value)

        return data

    finally:
        conn.close()


def save(data):

    defaults = default_db()

    for key, value in defaults.items():
        data.setdefault(key, value)

    for key, value in defaults["settings"].items():
        data["settings"].setdefault(key, value)

    ensure_database()
    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO app_data (id, data)
                VALUES (1, %s)
                ON CONFLICT (id)
                DO UPDATE SET data = EXCLUDED.data
            """, (Json(data),))

        conn.commit()

    finally:
        conn.close()


# =====================================================
# CALCULATION HELPERS
# =====================================================

def number(value, default=0):

    try:
        result = float(value or default)

        if result != result:
            return float(default)

        return result

    except (ValueError, TypeError):
        return float(default)


def quantity(value, default=1):

    try:
        result = int(float(value))
        return max(1, min(result, 10000))

    except (ValueError, TypeError):
        return default


def safe_days(value, default=1):

    try:
        result = int(float(value))
        return max(1, min(result, 365))

    except (ValueError, TypeError):
        return default


def item_amount(item):

    qty = number(item.get("qty", 1), 1)
    rate = number(item.get("rate", 0))
    days = safe_days(item.get("days", 1))

    if item.get("pricing_type", "fixed") == "per_day":
        return round(qty * rate * days, 2)

    return round(qty * rate, 2)


# =====================================================
# QUOTATION NUMBER
# =====================================================

def generate_quote_number(db):

    existing_numbers = {
        str(q.get("number", "")).strip()
        for q in db.get("quotes", [])
        if q.get("number")
    }

    while True:
        new_number = (
            "VP-"
            + datetime.now().strftime("%Y%m%d%H%M%S")
            + "-"
            + uuid.uuid4().hex[:4].upper()
        )

        if new_number not in existing_numbers:
            return new_number


def repair_quote_numbers(db):

    changed = False

    for quote in db.get("quotes", []):

        if not str(quote.get("number") or "").strip():
            quote["number"] = generate_quote_number(db)
            changed = True

    for booking in db.get("bookings", []):

        if not booking.get("quote_number"):

            quote = next(
                (
                    q for q in db.get("quotes", [])
                    if q.get("id") == booking.get("quote_id")
                ),
                None
            )

            if quote:
                booking["quote_number"] = quote.get("number", "")
                changed = True

    if changed:
        save(db)

    return changed


# =====================================================
# INVOICE NUMBER AND TOKEN
# =====================================================

def generate_invoice_number(db):

    existing_numbers = {
        str(x.get("number", "")).strip()
        for x in db.get("invoices", [])
        if x.get("number")
    }

    while True:
        new_number = (
            "VP-INV-"
            + datetime.now().strftime("%Y%m%d%H%M%S")
            + "-"
            + uuid.uuid4().hex[:4].upper()
        )

        if new_number not in existing_numbers:
            return new_number


def generate_invoice_token(db):

    existing_tokens = {
        x.get("share_token")
        for x in db.get("invoices", [])
        if x.get("share_token")
    }

    while True:
        token = uuid.uuid4().hex + uuid.uuid4().hex[:12]

        if token not in existing_tokens:
            return token


def repair_invoice_tokens(db):

    changed = False

    for invoice in db.get("invoices", []):

        if not invoice.get("share_token"):
            invoice["share_token"] = generate_invoice_token(db)
            changed = True

    if changed:
        save(db)

    return changed


# =====================================================
# GENERAL HELPERS
# =====================================================

def login_required(fn):

    @wraps(fn)
    def wrapper(*args, **kwargs):

        if not session.get("logged_in"):
            return redirect(url_for("login"))

        return fn(*args, **kwargs)

    return wrapper


def find_quote(db, token):

    return next(
        (
            x for x in db.get("quotes", [])
            if x.get("token") == token
        ),
        None
    )


def find_quote_by_id(db, quote_id):

    return next(
        (
            x for x in db.get("quotes", [])
            if x.get("id") == quote_id
        ),
        None
    )


def find_invoice(db, invoice_id):

    return next(
        (
            x for x in db.get("invoices", [])
            if x.get("id") == invoice_id
        ),
        None
    )


def find_shared_invoice(db, token):

    return next(
        (
            x for x in db.get("invoices", [])
            if x.get("share_token") == token
        ),
        None
    )


def render_quote(db, quote, public):

    return render_template(
        "quote.html",
        db=db,
        q=quote,
        public=public,
        packages=quote.get("package_catalog", db.get("packages", [])),
        addons=quote.get("addon_catalog", db.get("addons", []))
    )


# =====================================================
# EVENT SCHEDULE
# =====================================================

def get_event_schedule(form):

    event_dates = form.getlist("event_date[]")
    event_functions = form.getlist("event_function[]")
    event_times = form.getlist("event_time[]")

    event_schedule = []

    for index, event_date in enumerate(event_dates):

        function_name = (
            event_functions[index].strip()
            if index < len(event_functions)
            else ""
        )

        event_time = (
            event_times[index].strip()
            if index < len(event_times)
            else ""
        )

        if not event_date and not function_name and not event_time:
            continue

        display_date = event_date

        if event_date:
            try:
                display_date = datetime.strptime(
                    event_date,
                    "%Y-%m-%d"
                ).strftime("%a, %d %b %Y").replace(" 0", " ")
            except ValueError:
                pass

        event_schedule.append({
            "date": event_date,
            "display_date": display_date,
            "function": function_name,
            "time": event_time
        })

    return event_schedule


# =====================================================
# PHOTO UPLOAD
# =====================================================

def get_uploaded_photo():

    photo = (
        request.files.get("photo")
        or request.files.get("quote_photo")
    )

    if not photo or not photo.filename:
        return None, None

    allowed_types = [
        "image/jpeg",
        "image/png",
        "image/webp"
    ]

    if photo.mimetype not in allowed_types:
        return None, "Only JPG, PNG and WEBP photos are allowed."

    photo_bytes = photo.read()

    if not photo_bytes:
        return None, "Please select a valid photo."

    if len(photo_bytes) > 5 * 1024 * 1024:
        return None, "Photo size must be under 5 MB."

    encoded = base64.b64encode(photo_bytes).decode("utf-8")

    photo_data = f"data:{photo.mimetype};base64,{encoded}"

    return photo_data, None


# =====================================================
# BOOKING HELPER
# =====================================================

def create_booking(db, quote):

    existing = next(
        (
            b for b in db.get("bookings", [])
            if b.get("quote_id") == quote.get("id")
        ),
        None
    )

    if existing:

        existing.update({
            "quote_number": quote.get("number", ""),
            "client": quote.get("client", ""),
            "mobile": quote.get("mobile", ""),
            "email": quote.get("email", ""),
            "event": quote.get("event", ""),
            "venue": quote.get("venue", ""),
            "dates": quote.get("dates", ""),
            "event_schedule": quote.get("event_schedule", []),
            "package": quote.get("selected_package", ""),
            "addons": quote.get("selected_addons", []),
            "total": quote.get("total", 0)
        })

        return existing

    booking = {
        "id": uuid.uuid4().hex,
        "quote_id": quote.get("id", ""),
        "quote_number": quote.get("number", ""),
        "client": quote.get("client", ""),
        "mobile": quote.get("mobile", ""),
        "email": quote.get("email", ""),
        "event": quote.get("event", ""),
        "venue": quote.get("venue", ""),
        "dates": quote.get("dates", ""),
        "event_schedule": quote.get("event_schedule", []),
        "package": quote.get("selected_package", ""),
        "addons": quote.get("selected_addons", []),
        "total": quote.get("total", 0),
        "status": "Confirmed",
        "created": datetime.now().isoformat()
    }

    db.setdefault("bookings", []).append(booking)

    return booking


# =====================================================
# CREATE INVOICE FROM QUOTATION
# =====================================================

def create_invoice_from_quote(db, quote):

    existing = next(
        (
            invoice for invoice in db.get("invoices", [])
            if invoice.get("quote_id") == quote.get("id")
        ),
        None
    )

    if existing:

        if not existing.get("share_token"):
            existing["share_token"] = generate_invoice_token(db)

        return existing

    total = max(0, number(quote.get("total")))
    advance = max(0, number(quote.get("advance")))
    advance = min(advance, total)
    balance = max(0, total - advance)

    invoice_items = []

    for old_item in quote.get("items", []):

        item = dict(old_item)
        item.setdefault("days", 1)
        item.setdefault("pricing_type", "fixed")

        item["amount"] = round(
            number(
                item.get(
                    "amount",
                    number(item.get("qty", 1))
                    * number(item.get("rate", 0))
                )
            ),
            2
        )

        invoice_items.append(item)

    invoice = {
        "id": uuid.uuid4().hex,
        "number": generate_invoice_number(db),
        "share_token": generate_invoice_token(db),
        "quote_id": quote.get("id", ""),
        "quote_number": quote.get("number", ""),
        "client": quote.get("client", ""),
        "mobile": quote.get("mobile", ""),
        "email": quote.get("email", ""),
        "event": quote.get("event", ""),
        "venue": quote.get("venue", ""),
        "dates": quote.get("dates", ""),
        "items": invoice_items,
        "subtotal": number(quote.get("subtotal")),
        "discount": number(quote.get("discount")),
        "gst_rate": number(quote.get("gst_rate")),
        "gst": number(quote.get("gst")),
        "total": total,
        "advance": advance,
        "paid": advance,
        "balance": balance,
        "status": "Paid" if balance <= 0 else "Unpaid",
        "created": datetime.now().isoformat()
    }

    db.setdefault("invoices", []).append(invoice)

    return invoice


# =====================================================
# HOME AND LOGIN
# =====================================================

@app.route("/")
def home():

    if session.get("logged_in"):
        return redirect(url_for("dashboard"))

    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = os.environ.get("ADMIN_USER", "admin")
        password = os.environ.get("ADMIN_PASSWORD", "vinayak123")

        if (
            request.form.get("username", "") == username
            and request.form.get("password", "") == password
        ):

            session["logged_in"] = True

            return redirect(url_for("dashboard"))

        flash("Invalid username or password.")

    return render_template("login.html")


@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


# =====================================================
# DASHBOARD
# =====================================================

@app.route("/dashboard")
@login_required
def dashboard():

    db = load()

    repair_quote_numbers(db)
    repair_invoice_tokens(db)

    quotes = sorted(
        db.get("quotes", []),
        key=lambda x: x.get("created", ""),
        reverse=True
    )

    bookings = sorted(
        db.get("bookings", []),
        key=lambda x: x.get("created", ""),
        reverse=True
    )

    invoices = sorted(
        db.get("invoices", []),
        key=lambda x: x.get("created", ""),
        reverse=True
    )

    return render_template(
        "dashboard.html",
        db=db,
        quotes=quotes,
        bookings=bookings,
        invoices=invoices
    )


# =====================================================
# QUOTATION ITEM BUILDER
# =====================================================

def build_quote_items(form, db):

    items = []

    package_id = form.get("selected_package", "").strip()

    selected_package = next(
        (
            p for p in db.get("packages", [])
            if str(p.get("id")) == package_id
        ),
        None
    )

    selected_package_name = ""

    if selected_package:

        selected_package_name = selected_package.get("name", "")

        items.append({
            "name": selected_package_name,
            "qty": 1,
            "rate": max(0, number(selected_package.get("price")))
        })

    selected_addon_ids = form.getlist("selected_addons")
    selected_addons = []

    for addon_id in selected_addon_ids:

        addon = next(
            (
                a for a in db.get("addons", [])
                if str(a.get("id")) == str(addon_id)
            ),
            None
        )

        if not addon:
            continue

        addon_qty = quantity(
            form.get(f"addon_qty_{addon_id}", 1)
        )

        addon_rate = max(0, number(addon.get("price")))

        items.append({
            "name": addon.get("name", "Add-on"),
            "qty": addon_qty,
            "rate": addon_rate
        })

        selected_addons.append(addon.get("name", "Add-on"))

    names = form.getlist("item_name[]")
    quantities = form.getlist("item_qty[]")
    rates = form.getlist("item_rate[]")

    for index, name in enumerate(names):

        name = name.strip()

        if not name:
            continue

        qty = max(
            0,
            number(
                quantities[index] if index < len(quantities) else 1,
                1
            )
        )

        rate = max(
            0,
            number(
                rates[index] if index < len(rates) else 0
            )
        )

        items.append({
            "name": name,
            "qty": qty,
            "rate": rate
        })

    return items, selected_package_name, selected_addons


# =====================================================
# QUOTATION CALCULATION
# =====================================================

def calculate_quote(form, items):

    subtotal = sum(
        number(x.get("qty", 1)) * number(x.get("rate", 0))
        for x in items
    )

    discount = max(0, number(form.get("discount")))
    gst_rate = max(0, number(form.get("gst_rate")))
    advance = max(0, number(form.get("advance")))

    taxable = max(0, subtotal - discount)
    gst = taxable * gst_rate / 100
    total = taxable + gst
    balance = total - advance

    return {
        "subtotal": round(subtotal, 2),
        "discount": round(discount, 2),
        "gst_rate": round(gst_rate, 2),
        "gst": round(gst, 2),
        "total": round(total, 2),
        "advance": round(advance, 2),
        "balance": round(balance, 2)
    }


# =====================================================
# NEW QUOTATION
# =====================================================

@app.route("/quotes/new", methods=["GET", "POST"])
@login_required
def quote_new():

    db = load()
    repair_quote_numbers(db)

    if request.method == "GET":

        return render_template(
            "quote_form.html",
            db=db,
            packages=db.get("packages", []),
            addons=db.get("addons", []),
            next_quote_number=generate_quote_number(db),
            edit_mode=False,
            quote={}
        )

    submitted_number = request.form.get("number", "").strip()

    existing_numbers = {
        str(q.get("number", "")).strip()
        for q in db.get("quotes", [])
        if q.get("number")
    }

    if not submitted_number or submitted_number in existing_numbers:
        quotation_number = generate_quote_number(db)
    else:
        quotation_number = submitted_number

    photo_data, photo_error = get_uploaded_photo()

    if photo_error:
        flash(photo_error)
        return redirect(url_for("quote_new"))

    items, selected_package, selected_addons = build_quote_items(
        request.form,
        db
    )

    totals = calculate_quote(request.form, items)
    quote_id = uuid.uuid4().hex

    quote = {
        "id": quote_id,
        "token": uuid.uuid4().hex[:12],
        "number": quotation_number,
        "client": request.form.get("client", "").strip(),
        "mobile": request.form.get("mobile", "").strip(),
        "email": request.form.get("email", "").strip(),
        "event": request.form.get("event", "").strip(),
        "venue": request.form.get("venue", "").strip(),
        "dates": request.form.get("dates", "").strip(),
        "event_schedule": get_event_schedule(request.form),
        "valid": request.form.get("valid", "").strip(),
        "notes": request.form.get("notes", "").strip(),
        "design": request.form.get("design", "ivory"),
        "photo_data": photo_data or "",
        "items": items,
        "selected_package": selected_package,
        "selected_addons": selected_addons,
        "package_catalog": [
            dict(p) for p in db.get("packages", [])
        ],
        "addon_catalog": [
            dict(a) for a in db.get("addons", [])
        ],
        **totals,
        "status": "Draft",
        "created": datetime.now().isoformat()
    }

    db.setdefault("quotes", []).append(quote)
    save(db)

    return redirect(url_for("quote_view", quote_id=quote_id))


# =====================================================
# EDIT QUOTATION
# =====================================================

@app.route("/quotes/<quote_id>/edit", methods=["GET", "POST"])
@login_required
def quote_edit(quote_id):

    db = load()
    quote = find_quote_by_id(db, quote_id)

    if not quote:
        abort(404)

    if request.method == "GET":

        return render_template(
            "quote_form.html",
            db=db,
            packages=db.get("packages", []),
            addons=db.get("addons", []),
            quote=quote,
            edit_mode=True,
            next_quote_number=quote.get("number", "")
        )

    submitted_number = request.form.get("number", "").strip()

    if not submitted_number:
        submitted_number = quote.get("number", "")

    duplicate = any(
        q.get("id") != quote_id
        and str(q.get("number", "")).strip() == submitted_number
        for q in db.get("quotes", [])
    )

    if duplicate:
        flash("This quotation number already exists.")
        return redirect(url_for("quote_edit", quote_id=quote_id))

    photo_data, photo_error = get_uploaded_photo()

    if photo_error:
        flash(photo_error)
        return redirect(url_for("quote_edit", quote_id=quote_id))

    if not photo_data:
        photo_data = quote.get("photo_data", "")

    items, selected_package, selected_addons = build_quote_items(
        request.form,
        db
    )

    totals = calculate_quote(request.form, items)

    quote.update({
        "number": submitted_number,
        "client": request.form.get("client", "").strip(),
        "mobile": request.form.get("mobile", "").strip(),
        "email": request.form.get("email", "").strip(),
        "event": request.form.get("event", "").strip(),
        "venue": request.form.get("venue", "").strip(),
        "dates": request.form.get("dates", "").strip(),
        "event_schedule": get_event_schedule(request.form),
        "valid": request.form.get("valid", "").strip(),
        "notes": request.form.get("notes", "").strip(),
        "design": request.form.get("design", "ivory"),
        "photo_data": photo_data,
        "items": items,
        "selected_package": selected_package,
        "selected_addons": selected_addons,
        "package_catalog": [
            dict(p) for p in db.get("packages", [])
        ],
        "addon_catalog": [
            dict(a) for a in db.get("addons", [])
        ],
        **totals
    })

    for booking in db.get("bookings", []):

        if booking.get("quote_id") == quote_id:

            booking.update({
                "quote_number": quote.get("number", ""),
                "client": quote.get("client", ""),
                "mobile": quote.get("mobile", ""),
                "email": quote.get("email", ""),
                "event": quote.get("event", ""),
                "venue": quote.get("venue", ""),
                "dates": quote.get("dates", ""),
                "event_schedule": quote.get("event_schedule", []),
                "package": selected_package,
                "addons": selected_addons,
                "total": quote.get("total", 0)
            })

    save(db)
    flash("Quotation updated successfully.")

    return redirect(url_for("quote_view", quote_id=quote_id))


# =====================================================
# DELETE QUOTATION
# =====================================================

@app.route("/quotes/<quote_id>/delete", methods=["POST"])
@login_required
def quote_delete(quote_id):

    db = load()
    quote = find_quote_by_id(db, quote_id)

    if not quote:
        abort(404)

    db["quotes"] = [
        q for q in db.get("quotes", [])
        if q.get("id") != quote_id
    ]

    save(db)
    flash("Quotation deleted successfully.")

    return redirect(url_for("dashboard"))


# =====================================================
# VIEW QUOTATION
# =====================================================

@app.route("/quotes/<quote_id>")
@login_required
def quote_view(quote_id):

    db = load()
    quote = find_quote_by_id(db, quote_id)

    if not quote:
        abort(404)

    repair_quote_numbers(db)

    return render_quote(db, quote, False)


# =====================================================
# PUBLIC QUOTATION
# =====================================================

@app.route("/q/<token>")
def public_quote(token):

    db = load()
    quote = find_quote(db, token)

    if not quote:
        abort(404)

    repair_quote_numbers(db)

    if quote.get("status") == "Draft":
        quote["status"] = "Sent"
        save(db)

    return render_quote(db, quote, True)


# =====================================================
# CLIENT PACKAGE SELECTION
# =====================================================

@app.route("/q/<token>/choose", methods=["POST"])
def client_choose(token):

    db = load()
    quote = find_quote(db, token)

    if not quote:
        abort(404)

    repair_quote_numbers(db)

    if quote.get("status") in ["Accepted", "Rejected"]:
        flash("This proposal is already closed.")
        return redirect(url_for("public_quote", token=token))

    package_id = request.form.get("package_id", "")
    addon_ids = request.form.getlist("addon_ids")

    package_catalog = quote.get(
        "package_catalog",
        db.get("packages", [])
    )

    addon_catalog = quote.get(
        "addon_catalog",
        db.get("addons", [])
    )

    selected_package = None

    if package_id:

        selected_package = next(
            (
                p for p in package_catalog
                if str(p.get("id")) == str(package_id)
            ),
            None
        )

        if not selected_package:
            abort(400)

    selected_addons = []
    items = []

    if selected_package:

        items.append({
            "name": selected_package.get("name", "Package"),
            "qty": 1,
            "rate": number(selected_package.get("price"))
        })

    for addon_id in addon_ids:

        addon = next(
            (
                a for a in addon_catalog
                if str(a.get("id")) == str(addon_id)
            ),
            None
        )

        if not addon:
            continue

        addon_qty = quantity(
            request.form.get(f"addon_qty_{addon_id}", 1)
        )

        addon_rate = max(0, number(addon.get("price")))

        items.append({
            "name": addon.get("name", "Add-on"),
            "qty": addon_qty,
            "rate": addon_rate
        })

        selected_addons.append(addon.get("name", "Add-on"))

    subtotal = sum(
        number(x.get("qty", 1)) * number(x.get("rate", 0))
        for x in items
    )

    discount = max(0, number(quote.get("discount")))
    gst_rate = max(0, number(quote.get("gst_rate")))
    advance = max(0, number(quote.get("advance")))

    taxable = max(0, subtotal - discount)
    gst = taxable * gst_rate / 100
    total = taxable + gst

    quote["items"] = items
    quote["selected_package"] = (
        selected_package.get("name", "")
        if selected_package else ""
    )
    quote["selected_addons"] = selected_addons
    quote["subtotal"] = round(subtotal, 2)
    quote["gst"] = round(gst, 2)
    quote["total"] = round(total, 2)
    quote["balance"] = round(total - advance, 2)

    save(db)

    flash("Your package and add-on quantities have been saved.")

    return redirect(url_for("public_quote", token=token))


# =====================================================
# CLIENT ACCEPT / REJECT
# =====================================================

@app.route("/q/<token>/respond", methods=["POST"])
def client_quote_response(token):

    db = load()
    quote = find_quote(db, token)

    if not quote:
        abort(404)

    repair_quote_numbers(db)

    response = request.form.get("response")

    if response not in ["Accepted", "Rejected"]:
        abort(400)

    if quote.get("status") not in ["Accepted", "Rejected"]:

        quote["status"] = response

        if response == "Accepted":
            create_booking(db, quote)

        save(db)

    return redirect(url_for("public_quote", token=token))


# =====================================================
# ADMIN QUOTATION STATUS
# =====================================================

@app.route("/quotes/<quote_id>/status", methods=["POST"])
@login_required
def quote_status(quote_id):

    db = load()
    quote = find_quote_by_id(db, quote_id)

    if not quote:
        abort(404)

    repair_quote_numbers(db)

    status = request.form.get("status")

    allowed = [
        "Draft",
        "Sent",
        "Viewed",
        "Accepted",
        "Rejected"
    ]

    if status in allowed:

        quote["status"] = status

        if status == "Accepted":
            create_booking(db, quote)

        save(db)
        flash("Quotation status updated.")

    return redirect(url_for("quote_view", quote_id=quote_id))


# =====================================================
# BOOKINGS
# =====================================================

@app.route("/bookings")
@login_required
def bookings():

    db = load()

    booking_list = sorted(
        db.get("bookings", []),
        key=lambda x: x.get("created", ""),
        reverse=True
    )

    return render_template(
        "bookings.html",
        db=db,
        bookings=booking_list
    )


@app.route("/bookings/<booking_id>/edit", methods=["GET", "POST"])
@login_required
def booking_edit(booking_id):

    db = load()

    booking = next(
        (
            b for b in db.get("bookings", [])
            if b.get("id") == booking_id
        ),
        None
    )

    if not booking:
        abort(404)

    if request.method == "POST":

        booking.update({
            "client": request.form.get("client", "").strip(),
            "mobile": request.form.get("mobile", "").strip(),
            "email": request.form.get("email", "").strip(),
            "event": request.form.get("event", "").strip(),
            "venue": request.form.get("venue", "").strip(),
            "dates": request.form.get("dates", "").strip(),
            "status": request.form.get(
                "status",
                booking.get("status", "Confirmed")
            )
        })

        save(db)
        flash("Booking updated successfully.")

        return redirect(url_for("bookings"))

    return render_template(
        "booking_edit.html",
        booking=booking,
        db=db
    )


@app.route("/bookings/<booking_id>/status", methods=["POST"])
@login_required
def booking_status(booking_id):

    db = load()

    booking = next(
        (
            b for b in db.get("bookings", [])
            if b.get("id") == booking_id
        ),
        None
    )

    if not booking:
        abort(404)

    allowed = [
        "Confirmed",
        "Pending",
        "Completed",
        "Cancelled"
    ]

    status = request.form.get("status")

    if status in allowed:
        booking["status"] = status
        save(db)
        flash("Booking status updated.")

    return redirect(url_for("bookings"))


@app.route(
    "/bookings/<booking_id>/status",
    methods=["POST"],
    endpoint="booking_update_status"
)
@login_required
def booking_update_status(booking_id):

    return booking_status(booking_id)


# =====================================================
# PACKAGES AND ADD-ONS
# =====================================================

@app.route("/packages", methods=["GET", "POST"])
@login_required
def packages():

    db = load()

    if request.method == "POST":

        item_type = request.form.get("type", "package").strip()
        item_id = request.form.get("item_id", "").strip()
        name = request.form.get("name", "").strip()

        if item_type not in ["package", "addon"]:
            abort(400)

        if not name:
            flash("Name is required.")
            return redirect(url_for("packages"))

        collection_name = (
            "addons" if item_type == "addon"
            else "packages"
        )

        collection = db.setdefault(collection_name, [])

        price = max(0, number(request.form.get("price")))
        details = request.form.get("details", "").strip()

        if item_id:

            item = next(
                (
                    x for x in collection
                    if str(x.get("id")) == item_id
                ),
                None
            )

            if not item:
                abort(404)

            item.update({
                "name": name,
                "price": price,
                "details": details
            })

            if item_type == "package":
                item["features"] = request.form.get(
                    "features", ""
                ).strip()

            else:
                pricing_type = request.form.get(
                    "pricing_type", "fixed"
                )

                if pricing_type not in ["fixed", "per_day"]:
                    pricing_type = "fixed"

                item["pricing_type"] = pricing_type

            flash(
                "Add-on updated successfully."
                if item_type == "addon"
                else "Package updated successfully."
            )

        else:

            item = {
                "id": uuid.uuid4().hex,
                "name": name,
                "price": price,
                "details": details,
                "created": datetime.now().isoformat()
            }

            if item_type == "package":
                item["features"] = request.form.get(
                    "features", ""
                ).strip()

            else:
                pricing_type = request.form.get(
                    "pricing_type", "fixed"
                )

                if pricing_type not in ["fixed", "per_day"]:
                    pricing_type = "fixed"

                item["pricing_type"] = pricing_type

            collection.append(item)

            flash(
                "Add-on added successfully."
                if item_type == "addon"
                else "Package added successfully."
            )

        save(db)

        return redirect(url_for("packages"))

    return render_template(
        "packages.html",
        db=db,
        packages=db.get("packages", []),
        addons=db.get("addons", [])
    )


# =====================================================
# DELETE PACKAGE
# =====================================================

@app.route("/packages/<package_id>/delete", methods=["POST"])
@login_required
def package_delete(package_id):

    db = load()

    packages_list = db.get("packages", [])

    updated = [
        p for p in packages_list
        if str(p.get("id")) != str(package_id)
    ]

    if len(updated) == len(packages_list):
        abort(404)

    db["packages"] = updated

    save(db)

    flash("Package deleted successfully.")

    return redirect(url_for("packages"))


# =====================================================
# DELETE ADD-ON
# =====================================================

@app.route("/addons/<addon_id>/delete", methods=["POST"])
@login_required
def addon_delete(addon_id):

    db = load()

    addons_list = db.get("addons", [])

    updated = [
        a for a in addons_list
        if str(a.get("id")) != str(addon_id)
    ]

    if len(updated) == len(addons_list):
        abort(404)

    db["addons"] = updated

    save(db)

    flash("Add-on deleted successfully.")

    return redirect(url_for("packages"))


# =====================================================
# INVOICE ITEM BUILDER
# =====================================================

def build_invoice_items(form, db):

    items = []

    package_id = form.get("package_id", "").strip()

    package_days = safe_days(
        form.get("package_days", 1)
    )

    package = next(
        (
            p for p in db.get("packages", [])
            if str(p.get("id")) == package_id
        ),
        None
    )

    if package:

        package_price = max(0, number(package.get("price")))

        items.append({
            "name": package.get("name", "Package"),
            "package_id": package.get("id"),
            "qty": 1,
            "rate": package_price,
            "days": package_days,
            "pricing_type": "fixed",
            "amount": round(package_price, 2)
        })

    addon_ids = form.getlist("addon_ids")

    for addon_id in addon_ids:

        addon = next(
            (
                a for a in db.get("addons", [])
                if str(a.get("id")) == str(addon_id)
            ),
            None
        )

        if not addon:
            continue

        qty = quantity(
            form.get(f"addon_qty_{addon_id}", 1)
        )

        days = safe_days(
            form.get(f"addon_days_{addon_id}", 1)
        )

        rate = max(0, number(addon.get("price")))
        amount = qty * rate * days

        items.append({
            "name": addon.get("name", "Add-on"),
            "addon_id": addon.get("id"),
            "qty": qty,
            "rate": rate,
            "days": days,
            "pricing_type": "per_day",
            "amount": round(amount, 2)
        })

    names = form.getlist("item_name[]")
    quantities = form.getlist("item_qty[]")
    rates = form.getlist("item_rate[]")
    days_list = form.getlist("item_days[]")
    pricing_types = form.getlist("item_pricing_type[]")

    for index, name in enumerate(names):

        name = name.strip()

        if not name:
            continue

        qty = quantity(
            quantities[index] if index < len(quantities) else 1
        )

        rate = max(
            0,
            number(rates[index] if index < len(rates) else 0)
        )

        days = safe_days(
            days_list[index] if index < len(days_list) else 1
        )

        pricing_type = (
            pricing_types[index]
            if index < len(pricing_types)
            else "fixed"
        )

        if pricing_type not in ["fixed", "per_day"]:
            pricing_type = "fixed"

        amount = qty * rate

        if pricing_type == "per_day":
            amount *= days

        items.append({
            "name": name,
            "qty": qty,
            "rate": rate,
            "days": days,
            "pricing_type": pricing_type,
            "amount": round(amount, 2)
        })

    return items


# =====================================================
# INVOICE TOTALS
# =====================================================

def calculate_invoice_totals(form, items):

    subtotal = sum(
        number(item.get("amount"))
        for item in items
    )

    discount = max(0, number(form.get("discount")))
    gst_rate = max(0, number(form.get("gst_rate")))

    taxable = max(0, subtotal - discount)
    gst = taxable * gst_rate / 100
    total = taxable + gst

    paid = max(0, number(form.get("paid")))
    paid = min(paid, total)

    balance = max(0, total - paid)

    return {
        "subtotal": round(subtotal, 2),
        "discount": round(discount, 2),
        "gst_rate": round(gst_rate, 2),
        "gst": round(gst, 2),
        "total": round(total, 2),
        "paid": round(paid, 2),
        "balance": round(balance, 2),
        "status": "Paid" if balance <= 0 else "Unpaid"
    }


# =====================================================
# INVOICES LIST
# =====================================================

@app.route("/invoices")
@login_required
def invoices():

    db = load()

    repair_invoice_tokens(db)

    invoice_list = sorted(
        db.get("invoices", []),
        key=lambda x: x.get("created", ""),
        reverse=True
    )

    total_invoices = len(invoice_list)

    total_revenue = 0
    total_paid = 0
    total_pending = 0

    for invoice in invoice_list:

        invoice_total = max(
            0,
            number(invoice.get("total", 0))
        )

        invoice_paid = max(
            0,
            number(
                invoice.get(
                    "paid",
                    invoice.get("advance", 0)
                )
            )
        )

        invoice_paid = min(invoice_paid, invoice_total)

        invoice_balance = invoice.get("balance")

        if invoice_balance is None:
            invoice_balance = max(
                0,
                invoice_total - invoice_paid
            )
        else:
            invoice_balance = max(
                0,
                number(invoice_balance)
            )

        total_revenue += invoice_total
        total_paid += invoice_paid
        total_pending += invoice_balance

    return render_template(
        "invoices.html",
        db=db,
        invoices=invoice_list,
        total_invoices=total_invoices,
        total_revenue=round(total_revenue, 2),
        total_paid=round(total_paid, 2),
        total_pending=round(total_pending, 2),
        total_balance=round(total_pending, 2)
    )


# =====================================================
# CREATE INVOICE FROM QUOTATION
# =====================================================

@app.route("/quotes/<quote_id>/invoice", methods=["GET", "POST"])
@login_required
def invoice_from_quote(quote_id):

    db = load()
    quote = find_quote_by_id(db, quote_id)

    if not quote:
        abort(404)

    repair_invoice_tokens(db)

    existing = next(
        (
            inv for inv in db.get("invoices", [])
            if inv.get("quote_id") == quote_id
        ),
        None
    )

    if existing:
        flash("Invoice already exists for this quotation.")

        return redirect(
            url_for("invoice_view", invoice_id=existing.get("id"))
        )

    invoice = create_invoice_from_quote(db, quote)
    save(db)

    return redirect(
        url_for("invoice_view", invoice_id=invoice.get("id"))
    )


# =====================================================
# CREATE MANUAL INVOICE
# =====================================================

@app.route("/invoices/new", methods=["GET", "POST"])
@login_required
def invoice_new():

    db = load()
    repair_invoice_tokens(db)

    if request.method == "GET":

        return render_template(
            "invoice_form.html",
            db=db,
            s=db.get("settings", {}),
            packages=db.get("packages", []),
            addons=db.get("addons", []),
            invoice={},
            edit_mode=False
        )

    items = build_invoice_items(request.form, db)
    totals = calculate_invoice_totals(request.form, items)

    invoice = {
        "id": uuid.uuid4().hex,
        "number": generate_invoice_number(db),
        "share_token": generate_invoice_token(db),
        "quote_id": "",
        "quote_number": "",
        "client": request.form.get("client", "").strip(),
        "mobile": request.form.get("mobile", "").strip(),
        "email": request.form.get("email", "").strip(),
        "event": request.form.get("event", "").strip(),
        "venue": request.form.get("venue", "").strip(),
        "dates": request.form.get("dates", "").strip(),
        "items": items,
        **totals,
        "created": datetime.now().isoformat()
    }

    db.setdefault("invoices", []).append(invoice)
    save(db)

    return redirect(
        url_for("invoice_view", invoice_id=invoice["id"])
    )


# =====================================================
# EDIT INVOICE
# =====================================================

@app.route("/invoices/<invoice_id>/edit", methods=["GET", "POST"])
@login_required
def invoice_edit(invoice_id):

    db = load()
    invoice = find_invoice(db, invoice_id)

    if not invoice:
        abort(404)

    repair_invoice_tokens(db)

    if request.method == "GET":

        return render_template(
            "invoice_form.html",
            db=db,
            s=db.get("settings", {}),
            packages=db.get("packages", []),
            addons=db.get("addons", []),
            invoice=invoice,
            edit_mode=True
        )

    items = build_invoice_items(request.form, db)
    totals = calculate_invoice_totals(request.form, items)

    invoice.update({
        "client": request.form.get("client", "").strip(),
        "mobile": request.form.get("mobile", "").strip(),
        "email": request.form.get("email", "").strip(),
        "event": request.form.get("event", "").strip(),
        "venue": request.form.get("venue", "").strip(),
        "dates": request.form.get("dates", "").strip(),
        "items": items,
        **totals
    })

    save(db)
    flash("Invoice updated successfully.")

    return redirect(
        url_for("invoice_view", invoice_id=invoice_id)
    )


# =====================================================
# DELETE INVOICE
# =====================================================

@app.route("/invoices/<invoice_id>/delete", methods=["POST"])
@login_required
def invoice_delete(invoice_id):

    db = load()
    invoice = find_invoice(db, invoice_id)

    if not invoice:
        abort(404)

    db["invoices"] = [
        inv for inv in db.get("invoices", [])
        if inv.get("id") != invoice_id
    ]

    save(db)
    flash("Invoice deleted successfully.")

    return redirect(url_for("invoices"))


# =====================================================
# INVOICE VIEW
# =====================================================

@app.route("/invoices/<invoice_id>")
@login_required
def invoice_view(invoice_id):

    db = load()
    repair_invoice_tokens(db)

    invoice = find_invoice(db, invoice_id)

    if not invoice:
        abort(404)

    return render_template(
        "invoice.html",
        db=db,
        invoice=invoice,
        public=False
    )


# =====================================================
# PUBLIC INVOICE
# =====================================================

@app.route("/i/<token>")
def public_invoice(token):

    db = load()
    repair_invoice_tokens(db)

    invoice = find_shared_invoice(db, token)

    if not invoice:
        abort(404)

    return render_template(
        "invoice.html",
        db=db,
        invoice=invoice,
        public=True
    )


# =====================================================
# PUBLIC INVOICE PDF
# =====================================================

@app.route("/i/<token>/pdf")
def public_invoice_pdf(token):

    db = load()
    repair_invoice_tokens(db)

    invoice = find_shared_invoice(db, token)

    if not invoice:
        abort(404)

    try:

        from weasyprint import HTML

        html = render_template(
            "invoice.html",
            db=db,
            invoice=invoice,
            public=True,
            pdf_mode=True
        )

        pdf = HTML(
            string=html,
            base_url=request.url_root
        ).write_pdf()

        response = make_response(pdf)

        response.headers["Content-Type"] = "application/pdf"

        response.headers["Content-Disposition"] = (
            f'attachment; filename="{invoice.get("number", "invoice")}.pdf"'
        )

        return response

    except Exception:

        app.logger.exception("Invoice PDF generation failed")

        return "PDF generation failed.", 500


# =====================================================
# UPDATE INVOICE PAYMENT
# =====================================================

@app.route("/invoices/<invoice_id>/payment", methods=["POST"])
@login_required
def invoice_payment(invoice_id):

    db = load()
    invoice = find_invoice(db, invoice_id)

    if not invoice:
        abort(404)

    total = max(0, number(invoice.get("total")))
    paid = max(0, number(request.form.get("paid")))
    paid = min(paid, total)

    balance = max(0, total - paid)

    invoice["paid"] = round(paid, 2)
    invoice["balance"] = round(balance, 2)
    invoice["status"] = "Paid" if balance <= 0 else "Unpaid"

    save(db)
    flash("Payment updated successfully.")

    return redirect(
        url_for("invoice_view", invoice_id=invoice_id)
    )


# =====================================================
# BUSINESS SETTINGS
# =====================================================

@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():

    db = load()

    if request.method == "POST":

        db["settings"] = {
            "business_name": request.form.get("business_name", "").strip(),
            "owner_name": request.form.get("owner_name", "").strip(),
            "mobile": request.form.get("mobile", "").strip(),
            "email": request.form.get("email", "").strip(),
            "address": request.form.get("address", "").strip(),
            "gst_number": request.form.get("gst_number", "").strip(),
            "logo": request.form.get("logo", "").strip(),
            "terms": request.form.get("terms", "").strip()
        }

        save(db)
        flash("Settings saved successfully.")

        return redirect(url_for("settings"))

    return render_template(
        "settings.html",
        db=db,
        settings=db.get("settings", {})
    )


# =====================================================
# GALLERY BLUEPRINT
# =====================================================

app.register_blueprint(
    setup_gallery(load, save, login_required)
)


# =====================================================
# INVITATION BLUEPRINT
# =====================================================

app.register_blueprint(
    setup_invitations(load, save, login_required)
)


# =====================================================
# PWA MANIFEST
# =====================================================

@app.route("/manifest.json")
def pwa_manifest():

    response = app.send_static_file("manifest.json")

    response.headers["Content-Type"] = "application/manifest+json"
    response.headers["Cache-Control"] = "no-cache"

    return response


# =====================================================
# PWA SERVICE WORKER
# =====================================================

@app.route("/service-worker.js")
def service_worker():

    response = app.send_static_file("service-worker.js")

    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Content-Type"] = "application/javascript"
    response.headers["Cache-Control"] = "no-cache"

    return response


# =====================================================
# ANDROID DIGITAL ASSET LINKS
# =====================================================

@app.route("/.well-known/assetlinks.json")
def android_assetlinks():

    assetlinks_data = [
        {
            "relation": [
                "delegate_permission/common.handle_all_urls"
            ],
            "target": {
                "namespace": "android_app",
                "package_name": "com.onrender.vinayak_quotation.twa",
                "sha256_cert_fingerprints": [
                    "28:04:46:BF:0C:CF:9C:E9:AD:6E:68:CA:5F:80:BE:29:53:E2:60:75:95:70:D6:5E:A9:37:9E:2F:8C:BF:86:00"
                ]
            }
        }
    ]

    response = make_response(
        jsonify(assetlinks_data),
        200
    )

    response.headers["Content-Type"] = "application/json"
    response.headers["Cache-Control"] = "no-cache"

    return response


# =====================================================
# APPLICATION START
# =====================================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
