import os
import json
import uuid
from pathlib import Path
from functools import wraps
from datetime import datetime
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, abort
)
from werkzeug.security import check_password_hash

ROOT = Path(__file__).parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DB = DATA / "store.json"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")


def default_db():
    return {
        "quotes": [],
        "packages": [],
        "addons": [],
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


def load():
    if not DB.exists():
        data = default_db()
        save(data)
        return data

    try:
        with open(DB, "r", encoding="utf-8") as f:
            data = json.load(f)

        defaults = default_db()

        for key, value in defaults.items():
            if key not in data:
                data[key] = value

        for key, value in defaults["settings"].items():
            data["settings"].setdefault(key, value)

        return data

    except Exception:
        return default_db()


def save(data):
    temp = DB.with_suffix(".tmp")
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
    temp.replace(DB)


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def number(value, default=0):
    try:
        return float(value or default)
    except (ValueError, TypeError):
        return float(default)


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

        entered_user = request.form.get("username", "")
        entered_password = request.form.get("password", "")

        if entered_user == username and entered_password == password:
            session["logged_in"] = True
            return redirect(url_for("dashboard"))

        flash("Invalid username or password.")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    db = load()
    quotes = sorted(
        db["quotes"],
        key=lambda x: x.get("created", ""),
        reverse=True
    )
    return render_template(
        "dashboard.html",
        db=db,
        quotes=quotes
    )


@app.route("/quotes/new", methods=["GET", "POST"])
@login_required
def quote_new():
    db = load()

    if request.method == "GET":
        return render_template(
            "quote_form.html",
            db=db,
            packages=db["packages"],
            addons=db["addons"]
        )

    names = request.form.getlist("item_name[]")
    quantities = request.form.getlist("item_qty[]")
    rates = request.form.getlist("item_rate[]")

    items = []

    for index, name in enumerate(names):
        name = name.strip()
        if not name:
            continue

        qty = number(
            quantities[index] if index < len(quantities) else 1,
            1
        )
        rate = number(
            rates[index] if index < len(rates) else 0
        )

        items.append({
            "name": name,
            "qty": qty,
            "rate": rate
        })

    subtotal = sum(x["qty"] * x["rate"] for x in items)

    discount = number(request.form.get("discount"))
    gst_rate = number(request.form.get("gst_rate"))
    advance = number(request.form.get("advance"))

    taxable = max(0, subtotal - discount)
    gst = taxable * gst_rate / 100
    total = taxable + gst
    balance = total - advance

    quote_id = uuid.uuid4().hex
    token = uuid.uuid4().hex[:12]

    quote = {
        "id": quote_id,
        "token": token,
        "number": request.form.get("number") or
                  "VP-" + datetime.now().strftime("%Y%m%d%H%M%S"),
        "client": request.form.get("client", ""),
        "mobile": request.form.get("mobile", ""),
        "email": request.form.get("email", ""),
        "event": request.form.get("event", ""),
        "venue": request.form.get("venue", ""),
        "dates": request.form.get("dates", ""),
        "valid": request.form.get("valid", ""),
        "notes": request.form.get("notes", ""),
        "design": request.form.get("design", "ivory"),
        "items": items,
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

    return redirect(url_for("quote_view", quote_id=quote_id))


@app.route("/quotes/<quote_id>")
@login_required
def quote_view(quote_id):
    db = load()

    quote = next(
        (x for x in db["quotes"] if x["id"] == quote_id),
        None
    )

    if not quote:
        abort(404)

    return render_template(
        "quote.html",
        db=db,
        q=quote,
        public=False
    )


@app.route("/q/<token>")
def public_quote(token):
    db = load()

    quote = next(
        (x for x in db["quotes"] if x["token"] == token),
        None
    )

    if not quote:
        abort(404)

    if quote["status"] == "Draft":
        quote["status"] = "Sent"
        save(db)

    return render_template(
        "quote.html",
        db=db,
        q=quote,
        public=True
    )


@app.route("/q/<token>/respond", methods=["POST"])
def client_quote_response(token):
    db = load()

    quote = next(
        (x for x in db["quotes"] if x["token"] == token),
        None
    )

    if not quote:
        abort(404)

    response = request.form.get("response")

    if response not in ["Accepted", "Rejected"]:
        abort(400)

    if quote["status"] not in ["Accepted", "Rejected"]:
        quote["status"] = response
        save(db)

        flash("Your quotation response has been recorded.")

    return redirect(url_for("public_quote", token=token))


@app.route("/quotes/<quote_id>/status", methods=["POST"])
@login_required
def quote_status(quote_id):
    db = load()

    quote = next(
        (x for x in db["quotes"] if x["id"] == quote_id),
        None
    )

    if not quote:
        abort(404)

    status = request.form.get("status")

    allowed = [
        "Draft", "Sent", "Viewed", "Accepted", "Rejected"
    ]

    if status in allowed:
        quote["status"] = status
        save(db)
        flash("Quotation status updated.")

    return redirect(url_for("quote_view", quote_id=quote_id))


@app.route("/packages", methods=["GET", "POST"])
@login_required
def packages():
    db = load()

    if request.method == "POST":
        item_type = request.form.get("type")

        item = {
            "id": uuid.uuid4().hex,
            "name": request.form.get("name", "").strip(),
            "price": number(request.form.get("price")),
            "details": request.form.get("details", "")
        }

        if not item["name"]:
            flash("Please enter a name.")
            return redirect(url_for("packages"))

        if item_type == "package":
            db["packages"].append(item)
            flash("Package saved successfully.")

        elif item_type == "addon":
            db["addons"].append(item)
            flash("Add-on saved successfully.")

        else:
            abort(400)

        save(db)
        return redirect(url_for("packages"))

    return render_template(
        "packages.html",
        db=db
    )


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    db = load()

    if request.method == "POST":
        fields = [
            "studio", "tagline", "phone",
            "email", "address", "gst", "terms"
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


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
