import os, json, uuid
from pathlib import Path
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.security import generate_password_hash, check_password_hash

ROOT = Path(__file__).parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DB = DATA / "store.json"
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-launch")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "vinayak123")

def load():
    if DB.exists():
        try: return json.loads(DB.read_text(encoding="utf-8"))
        except Exception: pass
    return {"quotes": [], "packages": [], "addons": [], "settings": {
        "studio":"VINAYAK PHOTOGRAPHY", "tagline":"The Wedding Storyteller",
        "phone":"", "email":"", "address":"", "gst":"", "logo":"/static/logo.png",
        "terms":"Booking confirmation requires advance payment. Remaining amount is payable as agreed."
    }}
def save(db): DB.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
def login_required(fn):
    @wraps(fn)
    def wrap(*a, **kw):
        if not session.get("logged_in"): return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrap

@app.route("/")
def home():
    return redirect(url_for("dashboard") if session.get("logged_in") else url_for("login"))

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        if request.form.get("username")==ADMIN_USER and request.form.get("password")==ADMIN_PASSWORD:
            session["logged_in"]=True
            return redirect(url_for("dashboard"))
        flash("Login details are incorrect.")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    db=load()
    return render_template("dashboard.html", db=db, quotes=db["quotes"])

@app.route("/quotes/new", methods=["GET","POST"])
@login_required
def quote_new():
    db=load()
    if request.method=="POST":
        items=[]
        names=request.form.getlist("item_name[]")
        qtys=request.form.getlist("item_qty[]")
        rates=request.form.getlist("item_rate[]")
        for n,q,r in zip(names,qtys,rates):
            if n.strip():
                try: items.append({"name":n.strip(),"qty":float(q or 1),"rate":float(r or 0)})
                except ValueError: pass
        subtotal=sum(x["qty"]*x["rate"] for x in items)
        discount=float(request.form.get("discount") or 0)
        gst_rate=float(request.form.get("gst_rate") or 0)
        taxable=max(0,subtotal-discount)
        gst=taxable*gst_rate/100
        total=taxable+gst
        advance=float(request.form.get("advance") or 0)
        quote={"id":uuid.uuid4().hex[:10],"number":request.form.get("number") or "VP-"+str(len(db["quotes"])+1001),
          "token":uuid.uuid4().hex,"client":request.form.get("client",""),"mobile":request.form.get("mobile",""),
          "email":request.form.get("email",""),"event":request.form.get("event",""),"venue":request.form.get("venue",""),
          "dates":request.form.get("dates",""),"notes":request.form.get("notes",""),"valid":request.form.get("valid",""),
          "design":request.form.get("design","ivory"),"items":items,"subtotal":subtotal,"discount":discount,
          "gst_rate":gst_rate,"gst":gst,"total":total,"advance":advance,"balance":total-advance,
          "status":"Draft"}
        db["quotes"].insert(0,quote); save(db)
        return redirect(url_for("quote_view", quote_id=quote["id"]))
    return render_template("quote_form.html", db=db)

@app.route("/quotes/<quote_id>")
@login_required
def quote_view(quote_id):
    db=load()
    q=next((x for x in db["quotes"] if x["id"]==quote_id),None)
    if not q: abort(404)
    return render_template("quote.html", q=q, db=db, public=False)

@app.route("/q/<token>")
def public_quote(token):
    db=load()
    q=next((x for x in db["quotes"] if x["token"]==token),None)
    if not q: abort(404)
    if q["status"]=="Draft": q["status"]="Sent"; save(db)
    return render_template("quote.html", q=q, db=db, public=True)

@app.post("/quotes/<quote_id>/status")
@login_required
def quote_status(quote_id):
    db=load()
    q=next((x for x in db["quotes"] if x["id"]==quote_id),None)
    if not q: abort(404)
    q["status"]=request.form.get("status","Draft"); save(db)
    return redirect(url_for("quote_view", quote_id=quote_id))

@app.route("/packages", methods=["GET","POST"])
@login_required
def packages():
    db=load()
    if request.method=="POST":
        typ=request.form.get("type")
        obj={"id":uuid.uuid4().hex[:8],"name":request.form.get("name","").strip(),"price":float(request.form.get("price") or 0),"details":request.form.get("details","")}
        if obj["name"]: db["addons" if typ=="addon" else "packages"].append(obj); save(db)
        return redirect(url_for("packages"))
    return render_template("packages.html", db=db)

@app.route("/settings", methods=["GET","POST"])
@login_required
def settings():
    db=load()
    if request.method=="POST":
        for k in ["studio","tagline","phone","email","address","gst","terms"]:
            db["settings"][k]=request.form.get(k,"")
        save(db); flash("Settings saved.")
        return redirect(url_for("settings"))
    return render_template("settings.html", s=db["settings"])

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=False)
