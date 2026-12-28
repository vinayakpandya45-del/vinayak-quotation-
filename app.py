import os
import json
import uuid
import base64

from io import BytesIO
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
    make_response
)

from gallery_routes import setup_gallery
from invitation_routes import setup_invitations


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


# ---------------- DATABASE ----------------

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

                        with open(
                            DB,
                            "r",
                            encoding="utf-8"
                        ) as file:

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


# ---------------- NUMBER HELPERS ----------------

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

    pricing_type = item.get(
        "pricing_type",
        "fixed"
    )

    if pricing_type == "per_day":

        return round(qty * rate * days, 2)

    return round(qty * rate, 2)


# ---------------- QUOTATION NUMBER ----------------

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

                booking["quote_number"] = quote.get(
                    "number",
                    ""
                )

                changed = True

    if changed:
        save(db)

    return changed


# ---------------- INVOICE NUMBER ----------------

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


# ---------------- INVOICE SHARE TOKEN ----------------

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


# ---------------- GENERAL HELPERS ----------------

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
        packages=quote.get(
            "package_catalog",
            db.get("packages", [])
        ),
        addons=quote.get(
            "addon_catalog",
            db.get("addons", [])
        )
    )


# ---------------- BOOKING HELPER ----------------

def create_booking(db, quote):

    existing = next(
        (
            b for b in db.get("bookings", [])
            if b.get("quote_id") == quote["id"]
        ),
        None
    )

    if existing:

        existing.setdefault(
            "event_schedule",
            quote.get("event_schedule", [])
        )

        existing["quote_number"] = quote.get(
            "number",
            ""
        )

        return existing

    booking = {

        "id": uuid.uuid4().hex,

        "quote_id": quote["id"],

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

    db["bookings"].append(booking)

    return booking


# ---------------- CREATE INVOICE FROM QUOTATION ----------------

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

    total = max(
        0,
        number(quote.get("total"))
    )

    advance = max(
        0,
        number(quote.get("advance"))
    )

    advance = min(advance, total)

    balance = max(
        0,
        total - advance
    )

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


# ---------------- HOME ----------------

@app.route("/")
def home():

    if session.get("logged_in"):
        return redirect(url_for("dashboard"))

    return redirect(url_for("login"))


# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = os.environ.get(
            "ADMIN_USER",
            "admin"
        )

        password = os.environ.get(
            "ADMIN_PASSWORD",
            "vinayak123"
        )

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


# ---------------- DASHBOARD ----------------

@app.route("/dashboard")
@login_required
def dashboard():

    db = load()

    repair_quote_numbers(db)
    repair_invoice_tokens(db)

    quotes = sorted(
        db["quotes"],
        key=lambda x: x.get("created", ""),
        reverse=True
    )

    bookings = sorted(
        db["bookings"],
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


# ---------------- NEW QUOTATION ----------------

@app.route("/quotes/new", methods=["GET", "POST"])
@login_required
def quote_new():

    db = load()

    repair_quote_numbers(db)

    if request.method == "GET":

        next_quote_number = generate_quote_number(db)

        return render_template(
            "quote_form.html",
            db=db,
            packages=db["packages"],
            addons=db["addons"],
            next_quote_number=next_quote_number
        )

    submitted_number = request.form.get(
        "number",
        ""
    ).strip()

    existing_numbers = {
        str(q.get("number", "")).strip()
        for q in db.get("quotes", [])
        if q.get("number")
    }

    if (
        not submitted_number
        or submitted_number in existing_numbers
    ):

        quotation_number = generate_quote_number(db)

    else:

        quotation_number = submitted_number

    # PHOTO UPLOAD

    photo_data = ""

    photo = (
        request.files.get("photo")
        or request.files.get("quote_photo")
    )

    if photo and photo.filename:

        allowed_types = [
            "image/jpeg",
            "image/png",
            "image/webp"
        ]

        if photo.mimetype not in allowed_types:

            flash("Only JPG, PNG and WEBP photos are allowed.")

            return redirect(url_for("quote_new"))

        photo_bytes = photo.read()

        if len(photo_bytes) > 5 * 1024 * 1024:

            flash("Photo size must be under 5 MB.")

            return redirect(url_for("quote_new"))

        if not photo_bytes:

            flash("Please select a valid photo.")

            return redirect(url_for("quote_new"))

        encoded = base64.b64encode(
            photo_bytes
        ).decode("utf-8")

        photo_data = (
            f"data:{photo.mimetype};base64,{encoded}"
        )

    # EVENT SCHEDULE

    event_dates = request.form.getlist("event_date[]")

    event_functions = request.form.getlist("event_function[]")

    event_times = request.form.getlist("event_time[]")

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

        display_date = ""

        if event_date:

            try:

                parsed_date = datetime.strptime(
                    event_date,
                    "%Y-%m-%d"
                )

                display_date = parsed_date.strftime(
                    "%a, %d %b %Y"
                ).replace(" 0", " ")

            except ValueError:

                display_date = event_date

        event_schedule.append({

            "date": event_date,

            "display_date": display_date,

            "function": function_name,

            "time": event_time

        })

    # QUOTATION ITEMS

    names = request.form.getlist("item_name[]")

    quantities = request.form.getlist("item_qty[]")

    rates = request.form.getlist("item_rate[]")

    items = []

    for index, name in enumerate(names):

        name = name.strip()

        if not name:
            continue

        qty = number(
            quantities[index]
            if index < len(quantities)
            else 1,
            1
        )

        qty = max(0, qty)

        rate = max(
            0,
            number(
                rates[index]
                if index < len(rates)
                else 0
            )
        )

        items.append({

            "name": name,

            "qty": qty,

            "rate": rate

        })

    # ADD-ON QUANTITY

    selected_addon_ids = request.form.getlist("selected_addons")

    selected_addons = []

    addon_catalog = [
        dict(a)
        for a in db.get("addons", [])
    ]

    for addon_id in selected_addon_ids:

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
            request.form.get(
                f"addon_qty_{addon_id}",
                1
            )
        )

        addon_rate = max(
            0,
            number(addon.get("price"))
        )

        items.append({

            "name": addon.get("name", "Add-on"),

            "qty": addon_qty,

            "rate": addon_rate

        })

        selected_addons.append(
            addon.get("name", "Add-on")
        )

    # QUOTATION CALCULATION

    subtotal = sum(
        x["qty"] * x["rate"]
        for x in items
    )

    discount = max(
        0,
        number(request.form.get("discount"))
    )

    gst_rate = max(
        0,
        number(request.form.get("gst_rate"))
    )

    advance = max(
        0,
        number(request.form.get("advance"))
    )

    taxable = max(
        0,
        subtotal - discount
    )

    gst = taxable * gst_rate / 100

    total = taxable + gst

    balance = total - advance

    quote_id = uuid.uuid4().hex

    token = uuid.uuid4().hex[:12]

    quote = {

        "id": quote_id,

        "token": token,

        "number": quotation_number,

        "client": request.form.get("client", ""),

        "mobile": request.form.get("mobile", ""),

        "email": request.form.get("email", ""),

        "event": request.form.get("event", ""),

        "venue": request.form.get("venue", ""),

        "dates": request.form.get("dates", ""),

        "event_schedule": event_schedule,

        "valid": request.form.get("valid", ""),

        "notes": request.form.get("notes", ""),

        "design": request.form.get("design", "ivory"),

        "photo_data": photo_data,

        "items": items,

        "selected_package": "",

        "selected_addons": selected_addons,

        "package_catalog": [
            dict(p)
            for p in db.get("packages", [])
        ],

        "addon_catalog": addon_catalog,

        "subtotal": round(subtotal, 2),

        "discount": round(discount, 2),

        "gst_rate": gst_rate,

        "gst": round(gst, 2),

        "total": round(total, 2),

        "advance": round(advance, 2),

        "balance": round(balance, 2),

        "status": "Draft",

        "created": datetime.now().isoformat()

    }

    db["quotes"].append(quote)

    save(db)

    return redirect(
        url_for(
            "quote_view",
            quote_id=quote_id
        )
    )


# ---------------- VIEW QUOTATION ----------------

@app.route("/quotes/<quote_id>")
@login_required
def quote_view(quote_id):

    db = load()

    quote = next(
        (
            x for x in db["quotes"]
            if x["id"] == quote_id
        ),
        None
    )

    if not quote:
        abort(404)

    repair_quote_numbers(db)

    return render_quote(db, quote, False)


# ---------------- PUBLIC QUOTATION ----------------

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


# ---------------- CLIENT PACKAGE SELECTION ----------------

@app.route("/q/<token>/choose", methods=["POST"])
def client_choose(token):

    db = load()

    quote = find_quote(db, token)

    if not quote:
        abort(404)

    repair_quote_numbers(db)

    if quote.get("status") in ["Accepted", "Rejected"]:

        flash("This proposal is already closed.")

        return redirect(
            url_for(
                "public_quote",
                token=token
            )
        )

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

            "name": selected_package["name"],

            "qty": 1,

            "rate": number(selected_package["price"])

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
            request.form.get(
                f"addon_qty_{addon_id}",
                1
            )
        )

        addon_rate = max(
            0,
            number(addon.get("price"))
        )

        items.append({

            "name": addon.get("name", "Add-on"),

            "qty": addon_qty,

            "rate": addon_rate

        })

        selected_addons.append(
            addon.get("name", "Add-on")
        )

    subtotal = sum(
        number(x.get("qty", 1))
        * number(x.get("rate", 0))
        for x in items
    )

    discount = max(
        0,
        number(quote.get("discount"))
    )

    gst_rate = max(
        0,
        number(quote.get("gst_rate"))
    )

    advance = max(
        0,
        number(quote.get("advance"))
    )

    taxable = max(
        0,
        subtotal - discount
    )

    gst = taxable * gst_rate / 100

    total = taxable + gst

    quote["items"] = items

    quote["selected_package"] = (
        selected_package["name"]
        if selected_package
        else ""
    )

    quote["selected_addons"] = selected_addons

    quote["subtotal"] = round(subtotal, 2)

    quote["gst"] = round(gst, 2)

    quote["total"] = round(total, 2)

    quote["balance"] = round(
        total - advance,
        2
    )

    save(db)

    flash(
        "Your package and add-on quantities have been saved."
    )

    return redirect(
        url_for(
            "public_quote",
            token=token
        )
    )


# ---------------- CLIENT ACCEPT / REJECT ----------------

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

    return redirect(
        url_for(
            "public_quote",
            token=token
        )
    )


# ---------------- ADMIN QUOTATION STATUS ----------------

@app.route(
    "/quotes/<quote_id>/status",
    methods=["POST"]
)
@login_required
def quote_status(quote_id):

    db = load()

    quote = next(
        (
            x for x in db["quotes"]
            if x["id"] == quote_id
        ),
        None
    )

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

    return redirect(
        url_for(
            "quote_view",
            quote_id=quote_id
        )
    )


# ---------------- BOOKINGS ----------------

@app.route("/bookings")
@login_required
def bookings():

    db = load()

    repair_quote_numbers(db)

    for quote in db["quotes"]:

        if quote.get("status") in [
            "Accepted",
            "Confirmed"
        ]:

            create_booking(db, quote)

    save(db)

    all_bookings = sorted(
        db["bookings"],
        key=lambda x: x.get("created", ""),
        reverse=True
    )

    return render_template(
        "bookings.html",
        db=db,
        bookings=all_bookings
    )


# ---------------- EDIT BOOKING ----------------

@app.route(
    "/bookings/<booking_id>/edit",
    methods=["GET", "POST"]
)
@login_required
def booking_edit(booking_id):

    db = load()

    booking = next(
        (
            b for b in db["bookings"]
            if b.get("id") == booking_id
        ),
        None
    )

    if not booking:
        abort(404)

    if request.method == "POST":

        fields = [
            "client",
            "mobile",
            "email",
            "event",
            "venue",
            "dates",
            "package"
        ]

        for field in fields:

            booking[field] = request.form.get(
                field,
                booking.get(field, "")
            ).strip()

        booking["total"] = round(
            number(request.form.get("total")),
            2
        )

        booking["addons"] = [
            x.strip()
            for x in request.form.get(
                "addons",
                ""
            ).split(",")
            if x.strip()
        ]

        save(db)

        flash("Booking updated successfully.")

        return redirect(url_for("bookings"))

    return render_template(
        "booking_edit.html",
        booking=booking
    )


# ---------------- BOOKING STATUS ----------------

@app.route(
    "/bookings/<booking_id>/status",
    methods=["POST"]
)
@login_required
def booking_update_status(booking_id):

    db = load()

    booking = next(
        (
            b for b in db["bookings"]
            if b.get("id") == booking_id
        ),
        None
    )

    if not booking:
        abort(404)

    status = request.form.get("status")

    allowed_statuses = [
        "Confirmed",
        "Completed",
        "Cancelled"
    ]

    if status in allowed_statuses:

        booking["status"] = status

        save(db)

        flash("Booking status updated successfully.")

    return redirect(url_for("bookings"))


# ---------------- PACKAGES & ADDONS ----------------

@app.route(
    "/packages",
    methods=["GET", "POST"]
)
@login_required
def packages():

    db = load()

    if request.method == "POST":

        item_type = request.form.get(
            "type", ""
        ).strip()

        item_id = request.form.get(
            "item_id", ""
        ).strip()

        name = request.form.get(
            "name", ""
        ).strip()

        price = max(
            0,
            number(request.form.get("price"))
        )

        details = request.form.get(
            "details", ""
        ).strip()

        pricing_type = request.form.get(
            "pricing_type",
            "fixed"
        ).strip()

        if item_type not in ["package", "addon"]:
            abort(400)

        if pricing_type not in ["fixed", "per_day"]:
            pricing_type = "fixed"

        if not name:

            flash("Please enter a name.")

            return redirect(url_for("packages"))

        collection_name = (
            "packages"
            if item_type == "package"
            else "addons"
        )

        collection = db[collection_name]

        if item_id:

            existing_item = next(
                (
                    x for x in collection
                    if x.get("id") == item_id
                ),
                None
            )

            if not existing_item:
                abort(404)

            existing_item["name"] = name

            existing_item["price"] = price

            existing_item["details"] = details

            existing_item["pricing_type"] = (
                pricing_type
                if item_type == "addon"
                else "fixed"
            )

            flash(
                "Package updated successfully."
                if item_type == "package"
                else "Add-on updated successfully."
            )

        else:

            item = {

                "id": uuid.uuid4().hex,

                "name": name,

                "price": price,

                "details": details,

                "pricing_type": (
                    pricing_type
                    if item_type == "addon"
                    else "fixed"
                )

            }

            collection.append(item)

            flash(
                "Package saved successfully."
                if item_type == "package"
                else "Add-on saved successfully."
            )

        save(db)

        return redirect(url_for("packages"))

    return render_template(
        "packages.html",
        db=db
    )


# ---------------- INVOICE LIST ----------------

@app.route("/invoices")
@login_required
def invoices():

    db = load()

    repair_invoice_tokens(db)

    all_invoices = sorted(
        db.get("invoices", []),
        key=lambda x: x.get("created", ""),
        reverse=True
    )

    total_invoices = len(all_invoices)

    total_revenue = sum(
        number(x.get("total"))
        for x in all_invoices
    )

    total_paid = sum(
        number(x.get("paid", x.get("advance", 0)))
        for x in all_invoices
    )

    total_pending = sum(
        number(x.get("balance"))
        for x in all_invoices
    )

    return render_template(
        "invoices.html",
        invoices=all_invoices,
        total_invoices=total_invoices,
        total_revenue=total_revenue,
        total_paid=total_paid,
        total_pending=total_pending
    )


# ---------------- CREATE INVOICE FROM QUOTATION ----------------

@app.route(
    "/invoices/from-quote/<quote_id>",
    methods=["POST"]
)
@login_required
def invoice_from_quote(quote_id):

    db = load()

    quote = next(
        (
            x for x in db.get("quotes", [])
            if x.get("id") == quote_id
        ),
        None
    )

    if not quote:
        abort(404)

    if quote.get("status") not in [
        "Accepted",
        "Confirmed"
    ]:

        flash(
            "Only accepted quotations can be converted into invoices."
        )

        return redirect(
            url_for(
                "quote_view",
                quote_id=quote_id
            )
        )

    invoice = create_invoice_from_quote(db, quote)

    save(db)

    flash("Invoice created successfully.")

    return redirect(
        url_for(
            "invoice_view",
            invoice_id=invoice["id"]
        )
    )


# ---------------- CREATE MANUAL INVOICE ----------------

@app.route(
    "/invoices/new",
    methods=["GET", "POST"]
)
@login_required
def invoice_new():

    db = load()

    packages_list = db.get("packages", [])

    addons_list = db.get("addons", [])

    if request.method == "GET":

        return render_template(
            "invoice_form.html",
            db=db,
            s=db["settings"],
            packages=packages_list,
            addons=addons_list
        )

    # CLIENT DETAILS

    client = request.form.get(
        "client",
        ""
    ).strip()

    if not client:

        flash("Please enter client name.")

        return redirect(url_for("invoice_new"))

    # INVOICE ITEMS

    items = []

    # SELECTED PACKAGE

    package_id = request.form.get(
        "package_id",
        ""
    ).strip()

    package_days = safe_days(
        request.form.get("package_days", 1)
    )

    if package_id:

        selected_package = next(
            (
                p for p in packages_list
                if str(p.get("id")) == package_id
            ),
            None
        )

        if not selected_package:

            flash("Selected package was not found.")

            return redirect(url_for("invoice_new"))

        package_rate = max(
            0,
            number(selected_package.get("price"))
        )

        items.append({

            "name": selected_package.get(
                "name",
                "Package"
            ),

            "qty": 1,

            "rate": package_rate,

            "days": package_days,

            "pricing_type": "fixed",

            "amount": round(package_rate, 2)

        })

    # SELECTED ADD-ONS

    selected_addon_ids = request.form.getlist(
        "addon_ids"
    )

    for addon_id in selected_addon_ids:

        addon = next(
            (
                a for a in addons_list
                if str(a.get("id")) == str(addon_id)
            ),
            None
        )

        if not addon:
            continue

        addon_qty = quantity(
            request.form.get(
                f"addon_qty_{addon_id}",
                1
            )
        )

        addon_days = safe_days(
            request.form.get(
                f"addon_days_{addon_id}",
                1
            )
        )

        addon_rate = max(
            0,
            number(addon.get("price"))
        )

        addon_pricing_type = addon.get(
            "pricing_type",
            "fixed"
        )

        if addon_pricing_type not in ["fixed", "per_day"]:
            addon_pricing_type = "fixed"

        if addon_pricing_type == "per_day":

            amount = (
                addon_qty
                * addon_rate
                * addon_days
            )

        else:

            amount = (
                addon_qty
                * addon_rate
            )

        items.append({

            "name": addon.get(
                "name",
                "Add-on"
            ),

            "qty": addon_qty,

            "rate": addon_rate,

            "days": addon_days,

            "pricing_type": addon_pricing_type,

            "amount": round(amount, 2)

        })

    # CUSTOM ITEMS

    names = request.form.getlist("item_name[]")

    quantities = request.form.getlist("item_qty[]")

    rates = request.form.getlist("item_rate[]")

    days_list = request.form.getlist("item_days[]")

    pricing_types = request.form.getlist(
        "item_pricing_type[]"
    )

    for index, name in enumerate(names):

        name = name.strip()

        if not name:
            continue

        qty = quantity(
            quantities[index]
            if index < len(quantities)
            else 1
        )

        rate = max(
            0,
            number(
                rates[index]
                if index < len(rates)
                else 0
            )
        )

        days = safe_days(
            days_list[index]
            if index < len(days_list)
            else 1
        )

        pricing_type = (
            pricing_types[index]
            if index < len(pricing_types)
            else "fixed"
        )

        if pricing_type not in ["fixed", "per_day"]:
            pricing_type = "fixed"

        if pricing_type == "per_day":

            amount = qty * rate * days

        else:

            amount = qty * rate

        items.append({

            "name": name,

            "qty": qty,

            "rate": rate,

            "days": days,

            "pricing_type": pricing_type,

            "amount": round(amount, 2)

        })

    if not items:

        flash("Please add at least one invoice item.")

        return redirect(url_for("invoice_new"))

    # INVOICE CALCULATION

    subtotal = sum(
        number(item.get("amount"))
        for item in items
    )

    discount = max(
        0,
        number(request.form.get("discount"))
    )

    discount = min(
        discount,
        subtotal
    )

    gst_rate = max(
        0,
        number(request.form.get("gst_rate"))
    )

    taxable = max(
        0,
        subtotal - discount
    )

    gst = taxable * gst_rate / 100

    total = taxable + gst

    paid = max(
        0,
        number(request.form.get("paid"))
    )

    paid = min(paid, total)

    balance = max(
        0,
        total - paid
    )

    invoice = {

        "id": uuid.uuid4().hex,

        "number": generate_invoice_number(db),

        "share_token": generate_invoice_token(db),

        "quote_id": "",

        "quote_number": "",

        "client": client,

        "mobile": request.form.get(
            "mobile",
            ""
        ).strip(),

        "email": request.form.get(
            "email",
            ""
        ).strip(),

        "event": request.form.get(
            "event",
            ""
        ).strip(),

        "venue": request.form.get(
            "venue",
            ""
        ).strip(),

        "dates": request.form.get(
            "dates",
            ""
        ).strip(),

        "items": items,

        "subtotal": round(subtotal, 2),

        "discount": round(discount, 2),

        "gst_rate": gst_rate,

        "gst": round(gst, 2),

        "total": round(total, 2),

        "advance": round(paid, 2),

        "paid": round(paid, 2),

        "balance": round(balance, 2),

        "status": "Paid" if balance <= 0 else "Unpaid",

        "created": datetime.now().isoformat()

    }

    db.setdefault("invoices", []).append(invoice)

    save(db)

    flash("Invoice created successfully.")

    return redirect(
        url_for(
            "invoice_view",
            invoice_id=invoice["id"]
        )
    )


# ---------------- VIEW INVOICE ----------------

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
        invoice=invoice,
        db=db,
        s=db["settings"],
        public=False
    )


# ---------------- PUBLIC INVOICE VIEW ----------------

@app.route("/shared-invoice/<token>")
def public_invoice(token):

    db = load()

    invoice = find_shared_invoice(db, token)

    if not invoice:
        abort(404)

    response = make_response(
        render_template(
            "invoice.html",
            invoice=invoice,
            db=db,
            s=db["settings"],
            public=True
        )
    )

    response.headers["X-Robots-Tag"] = "noindex, nofollow"

    return response


# ---------------- INVOICE PDF DOWNLOAD ----------------

@app.route("/shared-invoice/<token>/pdf")
def public_invoice_pdf(token):

    db = load()

    invoice = find_shared_invoice(db, token)

    if not invoice:
        abort(404)

    try:

        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            Spacer,
            Table,
            TableStyle
        )

        buffer = BytesIO()

        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=18 * mm,
            leftMargin=18 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm
        )

        styles = getSampleStyleSheet()

        story = []

        settings_data = db.get("settings", {})

        studio = settings_data.get(
            "studio",
            "VINAYAK PHOTOGRAPHY"
        )

        story.append(
            Paragraph(
                studio,
                styles["Title"]
            )
        )

        story.append(
            Paragraph(
                "INVOICE",
                styles["Heading1"]
            )
        )

        story.append(Spacer(1, 8 * mm))

        story.append(
            Paragraph(
                "Invoice No: " + str(invoice.get("number", "")),
                styles["Normal"]
            )
        )

        story.append(
            Paragraph(
                "Date: " + str(invoice.get("created", ""))[:10],
                styles["Normal"]
            )
        )

        story.append(Spacer(1, 5 * mm))

        story.append(
            Paragraph(
                "Bill To: " + str(invoice.get("client", "")),
                styles["Normal"]
            )
        )

        story.append(
            Paragraph(
                "Phone: " + str(invoice.get("mobile", "")),
                styles["Normal"]
            )
        )

        story.append(
            Paragraph(
                "Email: " + str(invoice.get("email", "")),
                styles["Normal"]
            )
        )

        story.append(
            Paragraph(
                "Event: " + str(invoice.get("event", "")),
                styles["Normal"]
            )
        )

        story.append(Spacer(1, 8 * mm))

        table_data = [
            [
                "#",
                "Description",
                "Qty",
                "Days",
                "Rate",
                "Amount"
            ]
        ]

        for index, item in enumerate(
            invoice.get("items", []),
            1
        ):

            qty = number(item.get("qty", 1))

            rate = number(item.get("rate", 0))

            days = safe_days(item.get("days", 1))

            pricing_type = item.get(
                "pricing_type",
                "fixed"
            )

            amount = number(
                item.get(
                    "amount",
                    qty * rate * (
                        days
                        if pricing_type == "per_day"
                        else 1
                    )
                )
            )

            table_data.append([
                str(index),
                str(item.get("name", "Service")),
                str(qty),
                str(days),
                "Rs. " + f"{rate:.2f}",
                "Rs. " + f"{amount:.2f}"
            ])

        invoice_table = Table(
            table_data,
            colWidths=[
                9 * mm,
                48 * mm,
                14 * mm,
                14 * mm,
                32 * mm,
                35 * mm
            ]
        )

        invoice_table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#30251d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
                ("PADDING", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE")
            ])
        )

        story.append(invoice_table)

        story.append(Spacer(1, 10 * mm))

        summary_data = [
            ["Subtotal", f"Rs. {number(invoice.get('subtotal')):.2f}"],
            ["Discount", f"Rs. {number(invoice.get('discount')):.2f}"],
            ["GST", f"Rs. {number(invoice.get('gst')):.2f}"],
            ["Grand Total", f"Rs. {number(invoice.get('total')):.2f}"],
            ["Amount Paid", f"Rs. {number(invoice.get('paid', invoice.get('advance'))):.2f}"],
            ["Balance Due", f"Rs. {number(invoice.get('balance')):.2f}"]
        ]

        summary_table = Table(
            summary_data,
            colWidths=[75 * mm, 55 * mm],
            hAlign="RIGHT"
        )

        summary_table.setStyle(
            TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dddddd")),
                ("PADDING", (0, 0), (-1, -1), 8),
                ("FONTNAME", (0, -3), (-1, -3), "Helvetica-Bold"),
                ("BACKGROUND", (0, -3), (-1, -3), colors.HexColor("#f8f5ef"))
            ])
        )

        story.append(summary_table)

        story.append(Spacer(1, 12 * mm))

        story.append(
            Paragraph(
                str(settings_data.get(
                    "terms",
                    "Thank you for choosing VINAYAK PHOTOGRAPHY."
                )),
                styles["Normal"]
            )
        )

        doc.build(story)

        pdf_data = buffer.getvalue()

        buffer.close()

        response = make_response(pdf_data)

        response.headers["Content-Type"] = "application/pdf"

        response.headers["Content-Disposition"] = (
            'attachment; filename="'
            + str(invoice.get("number", "invoice"))
            + '.pdf"'
        )

        return response

    except ImportError:

        return (
            "PDF library is not installed. Please add reportlab to requirements.txt.",
            500
        )


# ---------------- INVOICE PAYMENT UPDATE ----------------

@app.route(
    "/invoices/<invoice_id>/payment",
    methods=["POST"]
)
@login_required
def invoice_payment(invoice_id):

    db = load()

    invoice = find_invoice(db, invoice_id)

    if not invoice:
        abort(404)

    if request.form.get("paid") is not None:

        paid = max(
            0,
            number(request.form.get("paid"))
        )

    else:

        additional_payment = max(
            0,
            number(request.form.get("amount"))
        )

        paid = number(
            invoice.get("paid", invoice.get("advance", 0))
        ) + additional_payment

    total = max(
        0,
        number(invoice.get("total"))
    )

    if paid > total:

        flash("Paid amount cannot exceed invoice total.")

        return redirect(
            url_for(
                "invoice_view",
                invoice_id=invoice_id
            )
        )

    invoice["paid"] = round(paid, 2)

    invoice["balance"] = round(
        total - paid,
        2
    )

    invoice["status"] = (
        "Paid"
        if invoice["balance"] <= 0
        else "Unpaid"
    )

    save(db)

    flash("Invoice payment updated successfully.")

    return redirect(
        url_for(
            "invoice_view",
            invoice_id=invoice_id
        )
    )


# ---------------- SETTINGS ----------------

@app.route(
    "/settings",
    methods=["GET", "POST"]
)
@login_required
def settings():

    db = load()

    if request.method == "POST":

        fields = [
            "studio",
            "tagline",
            "phone",
            "email",
            "address",
            "gst",
            "terms"
        ]

        for field in fields:

            db["settings"][field] = request.form.get(
                field,
                db["settings"].get(field, "")
            )

        save(db)

        flash("Studio settings saved.")

        return redirect(url_for("settings"))

    return render_template(
        "settings.html",
        db=db,
        s=db["settings"]
    )


# ---------------- EVENT GALLERY ----------------

app.register_blueprint(
    setup_gallery(
        load,
        save,
        login_required
    )
)


# ---------------- WEDDING INVITATIONS ----------------

app.register_blueprint(
    setup_invitations(
        load,
        save,
        login_required
    )
)


# ---------------- RUN ----------------

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
