# -*- coding: utf-8 -*-
"""RA7 CONTROL: web control plane for the original B9TGgFf xCLF engine."""
import os, re, json, time, hmac, hashlib, secrets, sqlite3, threading, asyncio
from contextlib import contextmanager
from pathlib import Path
from aiohttp import web
import app as engine
import friend as friend_api
from ra7_settings import MAX_UPLOADED_ACCOUNTS

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("RA7_CONTROL_DB", str(BASE / "ra7_control.sqlite3")))
SESSION_COOKIE = "ra7_owner_session"
SESSION_TTL = 12 * 3600
sessions = {}
sessions_lock = threading.RLock()
accounts = {}
accounts_lock = threading.RLock()
friend_last = {}
friend_lock = threading.Lock()


def _owner_password():
    value = os.environ.get("RA7_ADMIN_PASSWORD", "").strip()
    if value:
        if len(value) < 12:
            raise RuntimeError("RA7_ADMIN_PASSWORD must be at least 12 characters")
        return value
    path = BASE / ".ra7_owner_password"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    value = secrets.token_urlsafe(24)
    fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(value)
    print("[RA7 CONTROL] Owner password (save it):", value)
    return value

OWNER_PASSWORD = _owner_password()


@contextmanager
def db():
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS bot_accounts (
            uid TEXT PRIMARY KEY, encrypted_password BLOB NOT NULL, region TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'stopped',
            last_error TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS owner_sessions (
            token TEXT PRIMARY KEY, expires REAL NOT NULL
        )""")


def _enc(data: str) -> bytes:
    # AES-EAX using a private 0600 key file; never store plaintext credentials.
    from Crypto.Cipher import AES
    keyfile = BASE / ".ra7_credentials.key"
    if keyfile.exists(): key = keyfile.read_bytes()
    else:
        key = secrets.token_bytes(32)
        fd = os.open(str(keyfile), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as f: f.write(key)
    cipher = AES.new(key, AES.MODE_EAX)
    ciphertext, tag = cipher.encrypt_and_digest(data.encode())
    return cipher.nonce + tag + ciphertext


def _dec(blob: bytes) -> str:
    from Crypto.Cipher import AES
    key = (BASE / ".ra7_credentials.key").read_bytes()
    raw = bytes(blob)
    cipher = AES.new(key, AES.MODE_EAX, nonce=raw[:16])
    return cipher.decrypt_and_verify(raw[32:], raw[16:32]).decode()


def _session_ok(request):
    token = request.cookies.get(SESSION_COOKIE, "")
    if not token:
        return False
    try:
        with db() as c:
            row = c.execute("SELECT expires FROM owner_sessions WHERE token=?", (token,)).fetchone()
            if row and float(row["expires"]) > time.time():
                return True
            c.execute("DELETE FROM owner_sessions WHERE token=?", (token,))
    except Exception as exc:
        print("[RA7 SESSION] validation:", type(exc).__name__, str(exc)[:160])
    return False


def require_owner(fn):
    async def wrapped(request):
        if not _session_ok(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return await fn(request)
    return wrapped


def _runtime(uid):
    with accounts_lock: rec = accounts.get(str(uid))
    if not rec: return None
    obj = rec.get("engine")
    if obj is None:
        obj = engine.connected_clients.get(str(uid))
    return obj


def _run(uid, password, region):
    """Create one isolated client using the region-aware xCLF from the merged engine."""
    uid = str(uid)
    with accounts_lock:
        rec = accounts.get(uid)
        if not rec or rec.get("stop").is_set():
            return
        rec["status"] = "connecting"
        rec["last_error"] = ""
    try:
        # xCLF in the merged B9TGgFf engine accepts (uid, password, region).
        # Keep construction inside this account's worker thread: its constructor
        # performs the original login and starts the original game connections.
        obj = engine.xCLF(uid, password, str(region or "ME").upper())
        with accounts_lock:
            rec = accounts.get(uid)
            if rec:
                rec["engine"] = obj
                if rec["stop"].is_set():
                    rec["status"] = "stopped"
                elif getattr(obj, "JwT_ToKen", None):
                    rec["status"] = "online"
                    rec["last_error"] = ""
                else:
                    rec["status"] = "error"
                    rec["last_error"] = "Login failed: authentication did not return a game token. Check the UID, original login password, selected region, and server response in the console."
                    try:
                        obj.Stop_Account()
                    except Exception:
                        pass
    except Exception as exc:
        # Clean up a partially-created client so a failed login cannot leave a ghost session.
        partial = engine.connected_clients.get(uid)
        if partial:
            try:
                partial.Stop_Account()
            except Exception:
                pass
        with accounts_lock:
            rec = accounts.get(uid)
            if rec:
                rec["status"] = "error"
                rec["last_error"] = f"{type(exc).__name__}: {exc}"[:240]
    finally:
        with accounts_lock:
            rec = accounts.get(uid)
            if rec and rec["stop"].is_set():
                rec["status"] = "stopped"


def _start(uid):
    uid = str(uid)
    with accounts_lock:
        rec = accounts.get(uid)
        if not rec: return False, "account_not_found"
        if rec.get("thread") and rec["thread"].is_alive(): return True, "already_running"
        rec["stop"] = threading.Event()
        rec["status"] = "starting"
        rec["last_error"] = ""
        password, region = rec["password"], rec["region"]
        t = threading.Thread(target=_run, args=(uid, password, region), daemon=True, name=f"ra7-{uid}")
        rec["thread"] = t
        t.start()
    with db() as c: c.execute("UPDATE bot_accounts SET enabled=1,status='starting',last_error='',updated=? WHERE uid=?", (time.time(), uid))
    return True, "starting"


def _stop(uid):
    uid = str(uid)
    with accounts_lock:
        rec = accounts.get(uid)
        if not rec: return False, "account_not_found"
        rec["stop"].set()
        rec["status"] = "stopping"
        obj = rec.get("engine") or engine.connected_clients.get(uid)
    if obj:
        try: obj.Stop_Account()
        except Exception as exc:
            with accounts_lock:
                if uid in accounts: accounts[uid]["last_error"] = str(exc)[:240]
    thread = rec.get("thread")
    if thread and thread is not threading.current_thread():
        thread.join(timeout=4)
    with db() as c: c.execute("UPDATE bot_accounts SET enabled=0,status='stopped',updated=? WHERE uid=?", (time.time(), uid))
    with accounts_lock:
        if uid in accounts: accounts[uid]["status"] = "stopped"
    return True, "stopped"


def load_accounts():
    init_db()
    with db() as c: rows = c.execute("SELECT * FROM bot_accounts").fetchall()
    for row in rows:
        try: password = _dec(row["encrypted_password"])
        except Exception:
            print("[RA7 CONTROL] Cannot decrypt credentials for UID", row["uid"])
            continue
        accounts[row["uid"]] = {"password": password, "region": row["region"],
                                "status": "starting" if int(row["enabled"] or 0) else "stopped",
                                "last_error": row["last_error"], "stop": threading.Event(),
                                "thread": None, "engine": None}
    # Accounts explicitly started by the owner remain enabled across web-service restarts.
    enabled_uids = [row["uid"] for row in rows if int(row["enabled"] or 0)]
    if enabled_uids:
        def restore_enabled_accounts():
            print(f"[RA7 AUTO START] restoring {len(enabled_uids)} enabled accounts")
            for account_uid in enabled_uids:
                try:
                    _start(account_uid)
                except Exception as exc:
                    print(f"[RA7 AUTO START] UID={account_uid}: {type(exc).__name__}: {exc}")
                time.sleep(2.0)
        threading.Thread(target=restore_enabled_accounts, daemon=True,
                         name="ra7-persistent-autostart").start()


async def home(request):
    return web.Response(text=HTML, content_type="text/html", charset="utf-8")


async def login(request):
    try: body = await request.json()
    except Exception: return web.json_response({"ok": False}, status=400)
    supplied = str(body.get("password", ""))
    if not hmac.compare_digest(supplied, OWNER_PASSWORD):
        await asyncio.sleep(0.7)
        return web.json_response({"ok": False, "error": "wrong_password"}, status=401)
    token = secrets.token_urlsafe(32)
    expiry = time.time() + SESSION_TTL
    with db() as c:
        c.execute("INSERT OR REPLACE INTO owner_sessions(token,expires) VALUES(?,?)", (token, expiry))
    resp = web.json_response({"ok": True})
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, secure=os.environ.get("RA7_COOKIE_SECURE", "0") == "1",
                    samesite="Strict", max_age=SESSION_TTL, path="/")
    return resp


@require_owner
async def logout(request):
    token = request.cookies.get(SESSION_COOKIE, "")
    with db() as c:
        c.execute("DELETE FROM owner_sessions WHERE token=?", (token,))
    resp = web.json_response({"ok": True}); resp.del_cookie(SESSION_COOKIE, path="/"); return resp


@require_owner
async def list_accounts(request):
    data = []
    with accounts_lock:
        items = list(accounts.items())
    for uid, rec in items:
        obj = rec.get("engine")
        status = rec.get("status", "stopped")
        if obj and getattr(obj, "JwT_ToKen", None) and not rec["stop"].is_set(): status = "online"
        data.append({"uid": uid, "region": rec["region"], "status": status,
                     "running": bool(rec.get("thread") and rec["thread"].is_alive()),
                     "last_error": rec.get("last_error", "")})
    return web.json_response({"ok": True, "accounts": data})


@require_owner
async def add_account(request):
    try: b = await request.json()
    except Exception: return web.json_response({"ok": False, "error": "invalid_json"}, status=400)
    uid = str(b.get("uid", "")).strip(); password = str(b.get("password", "")); region = str(b.get("region", "ME")).upper()
    if not uid.isdigit() or not (6 <= len(uid) <= 15) or not password or len(password) > 512:
        return web.json_response({"ok": False, "error": "invalid_credentials"}, status=400)
    if region not in {"ME", "EU", "BD", "IND", "ID", "PK", "VN", "TH", "BR", "NA"}:
        return web.json_response({"ok": False, "error": "invalid_region"}, status=400)
    with accounts_lock:
        if uid in accounts: return web.json_response({"ok": False, "error": "duplicate_uid"}, status=409)
    with db() as c:
        total = c.execute("SELECT COUNT(*) FROM bot_accounts").fetchone()[0]
    if total >= int(MAX_UPLOADED_ACCOUNTS):
        return web.json_response({"ok": False, "error": "account_limit_reached", "limit": MAX_UPLOADED_ACCOUNTS}, status=409)
    encrypted = _enc(password)
    now = time.time()
    try:
        with db() as c: c.execute("INSERT INTO bot_accounts(uid,encrypted_password,region,enabled,status,created,updated) VALUES(?,?,?,0,'stopped',?,?)", (uid, encrypted, region, now, now))
    except sqlite3.IntegrityError:
        return web.json_response({"ok": False, "error": "duplicate_uid"}, status=409)
    with accounts_lock:
        accounts[uid] = {"password": password, "region": region, "status": "stopped", "last_error": "", "stop": threading.Event(), "thread": None, "engine": None}
    # Adding an account means add + start. No second manual click is required.
    started, start_message = _start(uid)
    if not started:
        return web.json_response({"ok": False, "uid": uid, "error": start_message}, status=500)
    return web.json_response({"ok": True, "uid": uid, "status": "connecting", "message": "account_saved_and_starting"})


@require_owner
async def upload_accounts(request):
    """Import owner-confirmed id:password rows, encrypting passwords at rest."""
    try:
        reader = await request.multipart()
        fields = {}
        raw_file = b""
        async for part in reader:
            if part.name == "confirm_owner":
                fields[part.name] = (await part.text()).strip().lower()
            elif part.name == "accounts_file":
                raw_file = await part.read(decode=False)
        if fields.get("confirm_owner") not in {"yes", "true", "1", "on"}:
            return web.json_response({"ok": False, "error": "ownership_confirmation_required"}, status=400)
        if not raw_file or len(raw_file) > 1024 * 1024:
            return web.json_response({"ok": False, "error": "empty_or_too_large_file"}, status=400)
        content = raw_file.decode("utf-8-sig", errors="strict")
        parsed, invalid = [], 0
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" not in line:
                invalid += 1; continue
            uid, password = (x.strip() for x in line.split(":", 1))
            if not uid.isdigit() or not 6 <= len(uid) <= 15 or not password or len(password) > 512:
                invalid += 1; continue
            if not any(x[0] == uid for x in parsed):
                parsed.append((uid, password))
        with accounts_lock:
            existing = set(accounts)
        with db() as c:
            existing.update(r[0] for r in c.execute("SELECT uid FROM bot_accounts").fetchall())
        available = max(0, int(MAX_UPLOADED_ACCOUNTS) - len(existing))
        if available <= 0:
            return web.json_response({"ok": False, "error": "account_limit_reached", "limit": MAX_UPLOADED_ACCOUNTS}, status=409)
        accepted = [x for x in parsed if x[0] not in existing][:available]
        now = time.time(); added = []
        for uid, password in accepted:
            try:
                encrypted = _enc(password)
                with db() as c:
                    c.execute("INSERT INTO bot_accounts(uid,encrypted_password,region,enabled,status,created,updated) VALUES(?,?,?,0,'stopped',?,?)", (uid, encrypted, "ME", now, now))
                with accounts_lock:
                    accounts[uid] = {"password": password, "region": "ME", "status": "stopped", "last_error": "", "stop": threading.Event(), "thread": None, "engine": None}
                # Bulk import only stores encrypted credentials. Do not launch all
                # game clients during the HTTP upload request: simultaneous logins
                # can exhaust the host and make its reverse proxy return HTTP 502.
                added.append(uid)
            except sqlite3.IntegrityError:
                continue
        return web.json_response({"ok": True, "added": len(added), "skipped": invalid + len(parsed) - len(accepted), "limit": MAX_UPLOADED_ACCOUNTS, "remaining": max(0, MAX_UPLOADED_ACCOUNTS-len(existing)-len(added)), "message": "accounts_saved_stopped_start_manually"})
    except UnicodeDecodeError:
        return web.json_response({"ok": False, "error": "file_must_be_utf8"}, status=400)
    except Exception as exc:
        print("[RA7 IMPORT]", type(exc).__name__, str(exc)[:200])
        return web.json_response({"ok": False, "error": "import_failed"}, status=500)


@require_owner
async def start_all_accounts(request):
    """Start every stored account in a background worker to keep HTTP responsive."""
    with accounts_lock:
        uids = list(accounts.keys())
    def worker():
        started = 0
        # Persist intent first; the enabled flag survives a service restart.
        with db() as c:
            c.executemany("UPDATE bot_accounts SET enabled=1,updated=? WHERE uid=?",
                          [(time.time(), uid) for uid in uids])
        for uid in uids:
            try:
                ok, _ = _start(uid)
                if ok:
                    started += 1
            except Exception as exc:
                print(f"[RA7 START ALL] UID={uid}: {type(exc).__name__}: {exc}")
            # Stagger logins to avoid exhausting memory/CPU on small hosting plans.
            time.sleep(2.0)
        print(f"[RA7 START ALL] requested={len(uids)} accepted={started}")
    threading.Thread(target=worker, daemon=True, name="ra7-start-all").start()
    return web.json_response({"ok": True, "requested": len(uids), "message": "start_all_queued"})


@require_owner
async def account_action(request):
    uid = request.match_info["uid"]
    action = request.match_info["action"]
    if action == "start": ok, msg = _start(uid)
    elif action == "stop": ok, msg = _stop(uid)
    elif action == "restart":
        _stop(uid); await asyncio.sleep(0.4); ok, msg = _start(uid)
    elif action == "delete":
        _stop(uid)
        with accounts_lock: accounts.pop(uid, None)
        with db() as c: c.execute("DELETE FROM bot_accounts WHERE uid=?", (uid,))
        ok, msg = True, "deleted"
    else: return web.json_response({"ok": False, "error": "unknown_action"}, status=400)
    return web.json_response({"ok": bool(ok), "message": msg}, status=200 if ok else 404)


@require_owner
async def friend_request(request):
    try:
        b = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400)

    uid = str(b.get("bot_uid", "")).strip()
    target = str(b.get("target_uid", "")).strip()
    if not uid:
        return web.json_response({"ok": False, "error": "select_bot_account"}, status=400)
    if not target.isdigit() or not (6 <= len(target) <= 15):
        return web.json_response({"ok": False, "error": "invalid_target_uid"}, status=400)

    obj = _runtime(uid)
    token = str(getattr(obj, "JwT_ToKen", "") or "").strip() if obj else ""
    if not token:
        return web.json_response({"ok": False, "error": "bot_token_not_ready", "detail": "Wait until account status becomes online."}, status=409)

    with friend_lock:
        now = time.time()
        prev = friend_last.get(uid, 0)
        if now - prev < 30:
            return web.json_response({"ok": False, "error": "cooldown_30_seconds"}, status=429)
        friend_last[uid] = now

    try:
        login_data = {
            "token": token,
            "release_version": getattr(obj, "release_version", None) or "OB56",
            "server_url": getattr(obj, "client_url", None) or None,
        }
        # Keep the account worker independent from the one-off HTTP friend request.
        # A timeout/failure must not stop or log out the running game client.
        ok, result = await asyncio.wait_for(
            friend_api.send_friend_request(login_data, target, timeout=15.0),
            timeout=20.0
        )
        print(f"[RA7 FRIEND] bot={uid} target={target} result={result}")
        if not ok:
            return web.json_response({"ok": False, "error": str(result), "result": str(result)}, status=502)
        return web.json_response({"ok": True, "result": "sent"})
    except Exception as exc:
        print(f"[RA7 FRIEND] exception bot={uid}: {type(exc).__name__}: {exc}")
        return web.json_response({"ok": False, "error": "friend_request_internal_error", "detail": f"{type(exc).__name__}: {str(exc)[:180]}"}, status=500)


HTML = r"""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RA7 CONTROL</title><style>
:root{color-scheme:dark;--red:#ed2638;--bg:#09090d;--panel:#15151c;--muted:#a5a5b2}*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 85% 0,#351018 0,transparent 35%),var(--bg);color:#fff;font-family:Tahoma,Arial,sans-serif}.wrap{max-width:1050px;margin:auto;padding:22px}.head{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #44202a;padding:14px 0 22px}.logo{font-size:27px;font-weight:900;color:#fff}.logo b{color:var(--red)}.panel{background:#15151c;border:1px solid #33242a;border-radius:16px;padding:20px;margin:18px 0;box-shadow:0 12px 40px #0006}.hidden{display:none}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}input,select,button{width:100%;padding:13px;border-radius:10px;border:1px solid #39343b;background:#0d0d12;color:#fff;font-size:15px}button{background:var(--red);border:0;font-weight:bold;cursor:pointer}button.alt{background:#29242a}button.danger{background:#6e1822}.actions{display:flex;gap:7px;flex-wrap:wrap;margin-top:12px}.actions button{width:auto;flex:1;min-width:78px;font-size:13px;padding:10px}.muted{color:var(--muted)}.account{border:1px solid #353039;border-radius:12px;padding:14px;margin:10px 0;background:#101015}.status{color:#ffb84d}.status.online{color:#41df91}.msg{padding:10px;color:#ffb84d;min-height:22px}.title{font-size:20px;margin:0 0 15px}@media(max-width:550px){.wrap{padding:12px}.head{align-items:flex-start}.actions button{min-width:70px}}
</style><div class="wrap"><header class="head"><div class="logo">RA7 <b>CONTROL</b></div><div class="muted">إدارة محرك Free Fire الأصلي</div></header><section id="login" class="panel"><h2 class="title">دخول المالك</h2><input id="pw" type="password" placeholder="كلمة مرور المالك"><div style="height:10px"></div><button onclick="doLogin()">دخول لوحة التحكم</button><div id="loginMsg" class="msg"></div></section><main id="app" class="hidden"><section class="panel"><h2 class="title">رفع ملف الحسابات المملوكة</h2><p class="muted">صيغة كل سطر: UID:Password — يتم تشفير كلمات المرور عند الحفظ.</p><input id="accountsFile" type="file" accept=".txt,text/plain"><label style="display:flex;gap:10px;align-items:center;margin:12px 0"><input id="ownerConfirm" type="checkbox" style="width:auto"> أؤكد أن جميع الحسابات في الملف ملكي أو لدي إذن صريح لإدارتها.</label><button onclick="uploadAccounts()">تأكيد الملكية ورفع الحسابات</button><div id="uploadMsg" class="msg"></div><div class="muted">الحد الأقصى الحالي: يُضبط من ملف ra7_settings.py</div></section><section class="panel"><h2 class="title">إضافة حساب Free Fire موجود</h2><div class="grid"><input id="uid" placeholder="UID الحساب"><input id="pass" type="password" placeholder="كلمة مرور/بيانات الدخول الأصلية"><select id="region"><option value="ME">ME</option><option>EU</option><option>BD</option><option>IND</option><option>ID</option><option>PK</option><option>VN</option><option>TH</option><option>BR</option><option>NA</option></select><button onclick="addAccount()">إضافة الحساب</button></div><div id="addMsg" class="msg"></div></section><section class="panel"><h2 class="title">إرسال طلب صداقة</h2><div class="grid"><select id="friendBot"></select><input id="target" placeholder="UID اللاعب المستهدف"><button onclick="sendFriend()">إرسال طلب الصداقة</button></div><div id="friendMsg" class="msg"></div></section><section class="panel"><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap"><h2 class="title">الحسابات المُدارة</h2><div style="display:flex;gap:8px;flex-wrap:wrap"><button style="width:auto" onclick="startAll()">▶ تشغيل كل الحسابات</button><button class="alt" style="width:auto" onclick="refresh()">تحديث</button></div></div><div id="bulkMsg" class="msg"></div><div id="accounts"></div></section><button class="alt" onclick="doLogout()">تسجيل الخروج</button></main></div><script>
async function api(url,data){let r;try{r=await fetch(url,{method:data?'POST':'GET',headers:{'Content-Type':'application/json'},credentials:'same-origin',body:data?JSON.stringify(data):undefined})}catch(e){return {ok:false,error:'network_error'}}let j;try{j=await r.json()}catch(e){return {ok:false,error:'server_http_'+r.status}}if(r.status===401){document.getElementById('app').classList.add('hidden');document.getElementById('login').classList.remove('hidden')}return j}
async function doLogin(){let j=await api('/api/login',{password:pw.value});loginMsg.textContent=j.ok?'تم الدخول':'كلمة المرور غير صحيحة';if(j.ok){login.classList.add('hidden');app.classList.remove('hidden');refresh()}}
async function doLogout(){await api('/api/logout',{});app.classList.add('hidden');login.classList.remove('hidden')}
async function addAccount(){let j=await api('/api/accounts',{uid:uid.value,password:pass.value,region:region.value});addMsg.textContent=j.ok?'تم حفظ الحساب وبدأ تسجيل الدخول والتشغيل تلقائياً…':(j.error||'فشل');if(j.ok){uid.value='';pass.value='';refresh();setTimeout(refresh,2500);setTimeout(refresh,6000)}}
async function uploadAccounts(){let f=accountsFile.files[0];if(!f){uploadMsg.textContent='اختر ملف TXT أولاً';return}if(!ownerConfirm.checked){uploadMsg.textContent='يجب تأكيد ملكية الحسابات أو وجود إذن لإدارتها';return}let fd=new FormData();fd.append('accounts_file',f);fd.append('confirm_owner','yes');let r=await fetch('/api/accounts/upload',{method:'POST',body:fd,credentials:'same-origin'});let j;try{j=await r.json()}catch(e){uploadMsg.textContent='تعذر قراءة رد الخادم (HTTP '+r.status+')؛ تحقق من سجلات الخدمة';return}uploadMsg.textContent=j.ok?`تمت إضافة ${j.added} حساب؛ تم تجاوز ${j.skipped}؛ المتبقي ${j.remaining}`:(j.error||'فشل الرفع');if(j.ok){accountsFile.value='';ownerConfirm.checked=false;refresh();setTimeout(refresh,2500)}}
async function act(uid,a){if(a==='delete'&&!confirm('هل تريد حذف الحساب؟'))return;let j=await api(`/api/accounts/${encodeURIComponent(uid)}/${a}`,{});alert(j.message||j.error||'تم');refresh()}
async function startAll(){if(!confirm('هل تريد تشغيل جميع الحسابات المضافة؟'))return;let j=await api('/api/accounts/bulk/start',{});bulkMsg.textContent=j.ok?`تم إرسال أمر التشغيل لجميع الحسابات (${j.requested}). انتظر قليلاً ثم اضغط تحديث.`:(j.error||'فشل إرسال أمر التشغيل');setTimeout(refresh,1500);setTimeout(refresh,5000);setTimeout(refresh,10000)}
async function refresh(){let j=await api('/api/accounts');if(!j.ok)return;accounts.innerHTML='';friendBot.innerHTML='';for(let a of j.accounts){let o=document.createElement('option');o.value=a.uid;o.textContent=a.uid+' — '+a.status;friendBot.appendChild(o);let d=document.createElement('div');d.className='account';let st=a.status==='online'?'status online':'status';d.innerHTML=`<b>UID: ${a.uid}</b><div class="${st}">الحالة: ${a.status}</div><div class="muted">المنطقة: ${a.region} · ${a.running?'الخيط يعمل':'الخيط متوقف'}</div><div class="muted">آخر خطأ: ${a.last_error||'لا يوجد'}</div><div class="actions"><button onclick="act('${a.uid}','start')">تشغيل</button><button class="alt" onclick="act('${a.uid}','stop')">إيقاف</button><button class="alt" onclick="act('${a.uid}','restart')">إعادة تشغيل</button><button class="danger" onclick="act('${a.uid}','delete')">حذف</button></div>`;accounts.appendChild(d)}}
async function sendFriend(){friendMsg.textContent='جارٍ إرسال طلب الصداقة…';let j=await api('/api/friend',{bot_uid:friendBot.value,target_uid:target.value});friendMsg.textContent=j.ok?'✅ نجح إرسال الطلب: '+j.result:'⚠️ فشل الإرسال: '+(j.error||j.result||'unknown')+(j.detail?' — '+j.detail:'');if(j.error==='bot_token_not_ready')setTimeout(refresh,1500)}
</script></html>"""


def create_app():
    load_accounts()
    appweb = web.Application(client_max_size=2*1024*1024)
    appweb.router.add_get('/', home)
    appweb.router.add_post('/api/login', login)
    appweb.router.add_post('/api/logout', logout)
    appweb.router.add_get('/api/accounts', list_accounts)
    appweb.router.add_post('/api/accounts', add_account)
    appweb.router.add_post('/api/accounts/upload', upload_accounts)
    appweb.router.add_post('/api/accounts/bulk/start', start_all_accounts)
    appweb.router.add_post('/api/accounts/{uid}/{action}', account_action)
    appweb.router.add_post('/api/friend', friend_request)
    return appweb


def main():
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    print(f"RA7 CONTROL listening on http://{host}:{port}/")
    print("Owner password is stored in .ra7_owner_password (or RA7_ADMIN_PASSWORD env).")
    web.run_app(create_app(), host=host, port=port)

if __name__ == "__main__": main()
