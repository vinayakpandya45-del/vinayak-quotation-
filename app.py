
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
    make_response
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
# DATABASE CONNECTION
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

                # Import old JSON data only when PostgreSQL
                # does not already contain the application row.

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


# =====================================================
# NUMBER AND CALCULATION HELPERS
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

    pricing_type = item.get(
        "pricing_type",
        "fixed"
    )

    if pricing_type == "per_day":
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

                booking["quote_number"] = quote.get(
                    "number",
                    ""
                )

                changed = True

    if changed:
        save(db)

    return changed


# =====================================================
# INVOICE NUMBER AND SHARE TOKEN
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
        packages=quote.get(
            "package_catalog",
            db.get("packages", [])
        ),
        addons=quote.get(
            "addon_catalog",
            db.get("addons", [])
        )
    )


# =====================================================
# EVENT SCHEDULE HELPER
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
# PHOTO UPLOAD HELPER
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

    encoded = base64.b64encode(
        photo_bytes
    ).decode("utf-8")

    photo_data = (
        f"data:{photo.mimetype};base64,{encoded}"
    )

    return photo_data, None
