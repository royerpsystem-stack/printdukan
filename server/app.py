import os, io, hmac, hashlib, secrets, sqlite3, json, time
from functools import wraps
from flask import Flask, request, redirect, session, render_template, send_file, abort, g, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from pypdf import PdfReader
from PIL import Image, ImageOps
import qrcode, requests

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR", os.path.join(BASE, "data"))
FILES = os.path.join(DATA, "files")
os.makedirs(FILES, exist_ok=True)
DEMO = os.environ.get("DEMO") == "1"          # bina payment ke testing; asli dukaan me band rakhein
ADMIN_CODE = os.environ.get("ADMIN_CODE", "") # nayi dukaan jodne ka code

def secret_key():
    p = os.path.join(DATA, "secret.key")
    if not os.path.exists(p):
        with open(p, "w") as f: f.write(secrets.token_hex(32))
    return open(p).read()

app = Flask(__name__)
app.secret_key = secret_key()
app.config.update(MAX_CONTENT_LENGTH=20 * 1024 * 1024, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_HTTPONLY=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS shops(id TEXT PRIMARY KEY, name TEXT, password TEXT, token TEXT UNIQUE,
 rzp_key TEXT DEFAULT '', rzp_secret TEXT DEFAULT '', rates TEXT DEFAULT '{}',
 papers TEXT DEFAULT '["A4"]', color INTEGER DEFAULT 0, printer TEXT DEFAULT '', seen REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, shop TEXT, filename TEXT, pages INTEGER, paper TEXT,
 copies INTEGER, mode TEXT, amount INTEGER, status TEXT, order_id TEXT DEFAULT '', error TEXT DEFAULT '', created REAL);
"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(os.path.join(DATA, "print.db"), timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.executescript(SCHEMA)
    return g.db

@app.teardown_appcontext
def close(_):
    if "db" in g: g.db.close()

def q(sql, *a):
    cur = db().execute(sql, a); db().commit(); return cur

def shop_or_404(sid):
    return q("SELECT * FROM shops WHERE id=?", sid).fetchone() or abort(404)

def job_or_404(jid):
    return q("SELECT * FROM jobs WHERE id=?", jid).fetchone() or abort(404)

def path_of(jid): return os.path.join(FILES, jid + ".pdf")

def remove_file(jid):
    if os.path.exists(path_of(jid)): os.remove(path_of(jid))

@app.context_processor
def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    return {"csrf": session["csrf"], "demo": DEMO}

@app.before_request
def check_csrf():
    if request.method == "POST" and not request.path.startswith("/api/"):
        if not hmac.compare_digest(request.form.get("csrf", "x"), session.get("csrf", "")):
            abort(400, "Page purana ho gaya, refresh karein.")

@app.route("/")
def home(): return redirect("/login")

# ---------- Dukandar ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    err = ""
    if request.method == "POST":
        f = request.form
        if not ADMIN_CODE or not hmac.compare_digest(f["code"], ADMIN_CODE):
            err = "Admin code galat hai."
        elif len(f["password"]) < 8 or not f["name"].strip():
            err = "Naam likhein aur password kam se kam 8 akshar ka rakhein."
        else:
            sid = secrets.token_hex(4)
            q("INSERT INTO shops(id,name,password,token) VALUES(?,?,?,?)", sid, f["name"].strip(),
              generate_password_hash(f["password"]), secrets.token_urlsafe(24))
            session["shop"] = sid
            return redirect("/dashboard")
    return render_template("auth.html", mode="register", err=err)

@app.route("/login", methods=["GET", "POST"])
def login():
    err = ""
    if request.method == "POST":
        s = q("SELECT * FROM shops WHERE id=?", request.form["shop"].strip()).fetchone()
        if s and check_password_hash(s["password"], request.form["password"]):
            session["shop"] = s["id"]; return redirect("/dashboard")
        time.sleep(1); err = "Shop ID ya password galat hai."
    return render_template("auth.html", mode="login", err=err)

def owner(fn):
    @wraps(fn)
    def w(*a, **k):
        if "shop" not in session: return redirect("/login")
        return fn(shop_or_404(session["shop"]), *a, **k)
    return w

@app.route("/dashboard", methods=["GET", "POST"])
@owner
def dashboard(shop):
    if request.method == "POST":
        f = request.form
        rates = {}
        for p in json.loads(shop["papers"]):
            for m in ("bw", "color"):
                try:
                    v = float(f.get(f"rate_{p}_{m}", ""))
                    if 0 < v <= 10000: rates[f"{p}|{m}"] = round(v * 100)  # paise
                except ValueError: pass
        q("UPDATE shops SET name=?, rates=?, rzp_key=?, rzp_secret=? WHERE id=?",
          f["name"].strip() or shop["name"], json.dumps(rates), f["rzp_key"].strip(),
          f["rzp_secret"].strip() or shop["rzp_secret"], shop["id"])
        return redirect("/dashboard")
    jobs = q("SELECT * FROM jobs WHERE shop=? AND status!='draft' ORDER BY created DESC LIMIT 30", shop["id"]).fetchall()
    return render_template("dashboard.html", shop=shop, jobs=jobs, papers=json.loads(shop["papers"]),
                           rates=json.loads(shop["rates"]), online=time.time() - shop["seen"] < 30,
                           link=url_for("customer", sid=shop["id"], _external=True))

@app.route("/dashboard/retry/<jid>", methods=["POST"])
@owner
def retry(shop, jid):
    if os.path.exists(path_of(jid)):
        q("UPDATE jobs SET status='paid', error='' WHERE id=? AND shop=? AND status IN('failed','printing')", jid, shop["id"])
    return redirect("/dashboard")

@app.route("/qr/<sid>.png")
def qr(sid):
    shop_or_404(sid)
    b = io.BytesIO()
    qrcode.make(url_for("customer", sid=sid, _external=True), box_size=12).save(b, "PNG")
    b.seek(0)
    return send_file(b, mimetype="image/png")

@app.route("/logout", methods=["POST"])
def logout():
    session.clear(); return redirect("/login")

# ---------- Grahak ----------
def cleanup():
    # 2 ghante se purani bina-payment wali files hata do
    for r in q("SELECT id FROM jobs WHERE status IN('draft','pending') AND created<?", time.time() - 7200).fetchall():
        remove_file(r["id"]); q("UPDATE jobs SET status='expired' WHERE id=?", r["id"])

def save_as_pdf(up, dest):
    ext = up.filename.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        up.save(dest)
    elif ext in ("jpg", "jpeg", "png"):
        ImageOps.exif_transpose(Image.open(up.stream)).convert("RGB").save(dest, "PDF", resolution=150)
    else:
        raise ValueError("Sirf PDF, JPG ya PNG bhejein.")
    r = PdfReader(dest)
    if r.is_encrypted: raise ValueError("Password wali PDF nahi chalegi.")
    return len(r.pages)

@app.route("/s/<sid>", methods=["GET", "POST"])
def customer(sid):
    shop = shop_or_404(sid)
    rates = json.loads(shop["rates"])
    options = [(p, m, rates[f"{p}|{m}"]) for p in json.loads(shop["papers"]) for m in ("bw", "color")
               if f"{p}|{m}" in rates and (m == "bw" or shop["color"])]
    online = time.time() - shop["seen"] < 30
    can_pay = bool(shop["rzp_key"] and shop["rzp_secret"]) or DEMO
    err = ""
    if request.method == "POST" and online and can_pay:
        cleanup()
        jid = secrets.token_urlsafe(16)
        try:
            paper, mode = request.form["option"].split("|")
            rate = next(r for p, m, r in options if (p, m) == (paper, mode))
            copies = int(request.form["copies"])
            if not 1 <= copies <= 100: raise ValueError("Copies 1 se 100 ke beech rakhein.")
            up = request.files["file"]
            pages = save_as_pdf(up, path_of(jid))
            amount = rate * pages * copies
            if amount < 100: raise ValueError("Kam se kam ₹1 ka print hona chahiye.")
            q("INSERT INTO jobs(id,shop,filename,pages,paper,copies,mode,amount,status,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
              jid, sid, up.filename[:100], pages, paper, copies, mode, amount, "draft", time.time())
            return redirect(f"/job/{jid}")
        except ValueError as e:
            remove_file(jid); err = str(e)
        except Exception:
            app.logger.exception("upload"); remove_file(jid); err = "File padhi nahi ja saki."
    return render_template("customer.html", shop=shop, options=options, online=online, can_pay=can_pay, err=err)

def rzp(shop, method, path, **kw):
    r = requests.request(method, "https://api.razorpay.com/v1" + path,
                         auth=(shop["rzp_key"], shop["rzp_secret"]), timeout=15, **kw)
    r.raise_for_status(); return r.json()

def reconcile(job, shop):
    """Grahak payment ke baad page band kar de tab bhi order Razorpay se check ho jaye."""
    if job["status"] == "pending" and job["order_id"] and shop["rzp_key"]:
        try:
            if rzp(shop, "GET", "/orders/" + job["order_id"])["status"] == "paid":
                q("UPDATE jobs SET status='paid' WHERE id=? AND status='pending'", job["id"])
        except requests.RequestException:
            app.logger.warning("razorpay check fail")

@app.route("/job/<jid>")
def job(jid):
    j = job_or_404(jid); shop = shop_or_404(j["shop"])
    reconcile(j, shop); j = job_or_404(jid)
    err = ""
    if j["status"] in ("draft", "pending") and not j["order_id"] and shop["rzp_key"]:
        try:
            o = rzp(shop, "POST", "/orders", json={"amount": j["amount"], "currency": "INR",
                    "receipt": jid[:40], "payment_capture": 1})
            q("UPDATE jobs SET order_id=?, status='pending' WHERE id=?", o["id"], jid)
            j = job_or_404(jid)
        except requests.RequestException:
            err = "Payment shuru nahi ho paya. Dukandar ko batayein."
    return render_template("job.html", job=j, shop=shop, err=err)

@app.route("/job/<jid>/verify", methods=["POST"])
def verify(jid):
    j = job_or_404(jid); shop = shop_or_404(j["shop"])
    sign = hmac.new(shop["rzp_secret"].encode(),
                    f'{j["order_id"]}|{request.form["razorpay_payment_id"]}'.encode(), hashlib.sha256).hexdigest()
    if not j["order_id"] or not hmac.compare_digest(sign, request.form["razorpay_signature"]):
        abort(400, "Payment verify nahi hua.")
    q("UPDATE jobs SET status='paid' WHERE id=? AND status='pending'", jid)
    return redirect(f"/job/{jid}")

@app.route("/job/<jid>/demo-pay", methods=["POST"])
def demo_pay(jid):
    j = job_or_404(jid)
    if not DEMO or shop_or_404(j["shop"])["rzp_key"]: abort(403)
    q("UPDATE jobs SET status='paid' WHERE id=? AND status='draft'", jid)
    return redirect(f"/job/{jid}")

# ---------- Print program (Windows PC) ----------
def agent_shop():
    tok = request.headers.get("Authorization", "").removeprefix("Bearer ")
    return q("SELECT * FROM shops WHERE token=?", tok).fetchone() or abort(401)

@app.route("/api/agent/poll", methods=["POST"])
def poll():
    s = agent_shop(); d = request.get_json()
    papers = [p for p in d.get("papers", []) if p in ("A4", "A3", "A5", "Letter", "Legal")] or ["A4"]
    q("UPDATE shops SET seen=?, printer=?, papers=?, color=? WHERE id=?",
      time.time(), str(d.get("printer", ""))[:100], json.dumps(papers), int(bool(d.get("color"))), s["id"])
    for p in q("SELECT * FROM jobs WHERE shop=? AND status='pending' AND created>?", s["id"], time.time() - 900).fetchall():
        reconcile(p, s)
    j = q("SELECT * FROM jobs WHERE shop=? AND status='paid' ORDER BY created LIMIT 1", s["id"]).fetchone()
    if not j or q("UPDATE jobs SET status='printing' WHERE id=? AND status='paid'", j["id"]).rowcount != 1:
        return {"job": None}
    return {"job": {k: j[k] for k in ("id", "paper", "copies", "mode")}}

@app.route("/api/agent/file/<jid>")
def agent_file(jid):
    s = agent_shop(); j = job_or_404(jid)
    if j["shop"] != s["id"] or j["status"] != "printing": abort(404)
    return send_file(path_of(jid), mimetype="application/pdf")

@app.route("/api/agent/done/<jid>", methods=["POST"])
def done(jid):
    s = agent_shop(); j = job_or_404(jid)
    if j["shop"] != s["id"]: abort(404)
    d = request.get_json()
    if d.get("ok"):
        q("UPDATE jobs SET status='done' WHERE id=?", jid); remove_file(jid)
    else:
        q("UPDATE jobs SET status='failed', error=? WHERE id=?", str(d.get("error", ""))[:200], jid)
    return {"ok": True}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
