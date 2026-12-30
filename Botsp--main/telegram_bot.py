# telegram_bot.py — SPY BOT (Arabic, /spm /stp /list /allow /unallow /allowed)
import os, json, time, threading, logging
from pathlib import Path
from config import console, lock, bots_registry

try:
    import telebot
    from telebot import apihelper
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False

logger = logging.getLogger('telegram_bot')

BOT_NAME = "RA7 BOT"
DEVELOPER = "@jmt8f"

TELEGRAM_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '9038554834:AAHZk_DmNwSpEoAPsJET-n4G4GFPpp4-RXM').strip()
_ALLOWED_RAW = os.environ.get('TELEGRAM_ALLOWED_USERS', '9136922044').strip()

# ملف تخزين المسموحين
ALLOWED_FILE = Path(__file__).with_name('allowed.json')

# قفل للكتابة على الملف
_allowed_lock = threading.Lock()


def _load_allowed():
    """
    Returns dict:
      {
        "users": [int, int, ...],
        "groups": [int, int, ...],   # chat_ids للمجموعات المفتوحة
        "open_all": False
      }
    """
    data = {"users": [], "groups": [], "open_all": False}
    # 1) من env
    if _ALLOWED_RAW:
        for x in _ALLOWED_RAW.split(','):
            x = x.strip()
            if x.isdigit():
                data["users"].append(int(x))
    # 2) من الملف
    if ALLOWED_FILE.exists():
        try:
            j = json.loads(ALLOWED_FILE.read_text(encoding='utf-8'))
            if isinstance(j, dict):
                for x in j.get("users", []):
                    if isinstance(x, int) and x not in data["users"]:
                        data["users"].append(x)
                for x in j.get("groups", []):
                    if isinstance(x, int) and x not in data["groups"]:
                        data["groups"].append(x)
                data["open_all"] = bool(j.get("open_all", False))
        except Exception as e:
            logger.warning(f"_load_allowed: {e}")
    return data


def _save_allowed(data):
    with _allowed_lock:
        try:
            ALLOWED_FILE.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding='utf-8'
            )
        except Exception as e:
            logger.warning(f"_save_allowed: {e}")


def _is_allowed_user(user_id):
    d = _load_allowed()
    if d["open_all"]:
        return True
    return user_id in d["users"]


def _is_allowed_chat(chat_id, chat_type):
    """
    - private chat: check user
    - group/supergroup: check group list OR open_all
    """
    d = _load_allowed()
    if d["open_all"]:
        return True
    if chat_type in ('group', 'supergroup'):
        return chat_id in d["groups"]
    return True  # private handled by _is_allowed_user


def _safe_send(tb, chat_id, text, reply_to=None, tries=4):
    for i in range(tries):
        try:
            if reply_to:
                tb.send_message(chat_id, text, reply_to_message_id=reply_to)
            else:
                tb.send_message(chat_id, text)
            return True
        except Exception as e:
            logger.warning(f"send try {i+1}/{tries}: {e}")
            if i < tries - 1:
                time.sleep(1 + i)
    return False


def _online_count():
    with lock:
        return sum(1 for b in bots_registry
                   if b['bot'].connected and b['bot'].alive)


def start_telegram_bot():
    if not TELEGRAM_AVAILABLE:
        console.print('[yellow]⚠ pyTelegramBotAPI غير مثبت[/yellow]')
        return
    if not TELEGRAM_TOKEN:
        console.print('[yellow]⚠ TELEGRAM_BOT_TOKEN غير مضبوط[/yellow]')
        return

    apihelper.CONNECT_TIMEOUT = 30
    apihelper.READ_TIMEOUT = 30

    tb = telebot.TeleBot(TELEGRAM_TOKEN, parse_mode=None)

    # ========== /start ==========
    @tb.message_handler(commands=['start', 'help'])
    def cmd_start(message):
        if not _is_allowed_user(message.from_user.id):
            _safe_send(tb, message.chat.id, "⛔ غير مصرح ليك")
            return
        _safe_send(tb, message.chat.id,
            f"🕵️ {BOT_NAME}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "الأوامر المتاحة:\n\n"
            "• /spm <UID> — بدء السبام على الهدف\n"
            "• /spm <UID> <الحجم> — بحجم محدد (2-6)\n"
            "• /stp <UID> — إيقاف السبام\n"
            "• /list — قائمة الأهداف النشطة\n"
            "• /allow <ID> — السماح لمستخدم\n"
            "• /unallow <ID> — إلغاء السماح\n"
            "• /allowed — قائمة المسموحين\n"
            "• /allow (فـ مجموعة) — فتح البوت فـ المجموعة\n"
            "• /start — هاد القائمة\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"👨‍💻 المطور: {DEVELOPER}",
            reply_to=message.message_id)

    # ========== /spm ==========
    @tb.message_handler(commands=['spm'])
    def cmd_spm(message):
        chat_type = message.chat.type
        if chat_type == 'private':
            if not _is_allowed_user(message.from_user.id):
                _safe_send(tb, message.chat.id, "⛔ غير مصرح ليك")
                return
        else:
            if not _is_allowed_chat(message.chat.id, chat_type):
                _safe_send(tb, message.chat.id,
                    "⛔ البوت ماشي مفتوح فـ هاد المجموعة\n"
                    "استعمل /allow باش تفتحو")
                return

        try:
            parts = message.text.split()
            if len(parts) < 2 or not parts[1].isdigit():
                _safe_send(tb, message.chat.id,
                    "❌ الاستعمال:\n"
                    "• /spm <UID> — بدء السبام\n"
                    "• /spm <UID> <الحجم> — بحجم محدد (2-6)\n"
                    "مثال: /spm 18492095453 4")
                return

            target_uid = parts[1].strip()
            if not target_uid.isascii() or not target_uid.isdigit():
                _safe_send(tb, message.chat.id, "❌ UID خاصو يكون أرقام فقط")
                return

            size = None
            if len(parts) >= 3 and parts[2].strip().isdigit():
                size = int(parts[2].strip())

            online = _online_count()
            if online == 0:
                _safe_send(tb, message.chat.id,
                    "⚠ ماكاينش بوتات متصلة دابا!\n"
                    "تسنى شوية حتى يدخلو الحسابات")
                return

            from spam_manager import start_spam
            ok, msg = start_spam(target_uid, size=size)
            if ok:
                _safe_send(tb, message.chat.id,
                    f"🚀 بدا السبام\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"🎯 الهدف: {target_uid}\n"
                    f"📦 الحجم: {size or 'عشوائي'}\n"
                    f"🤖 بوتات متصلة: {online}\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"للإيقاف: /stp {target_uid}")
            else:
                _safe_send(tb, message.chat.id, f"❌ {msg}")
        except Exception as e:
            logger.exception(f"cmd_spm: {e}")
            _safe_send(tb, message.chat.id, f"❌ خطأ: {e}")

    # ========== /stp ==========
    @tb.message_handler(commands=['stp'])
    def cmd_stp(message):
        chat_type = message.chat.type
        if chat_type == 'private':
            if not _is_allowed_user(message.from_user.id):
                _safe_send(tb, message.chat.id, "⛔ غير مصرح ليك")
                return
        else:
            if not _is_allowed_chat(message.chat.id, chat_type):
                _safe_send(tb, message.chat.id, "⛔ البوت ماشي مفتوح هنا")
                return

        try:
            parts = message.text.split()
            if len(parts) < 2 or not parts[1].isdigit():
                _safe_send(tb, message.chat.id,
                    "❌ الاستعمال: /stp <UID>\n"
                    "مثال: /stp 18492095453")
                return
            target_uid = parts[1].strip()
            from spam_manager import stop_spam, is_spamming
            if not is_spamming(target_uid):
                _safe_send(tb, message.chat.id,
                    f"⚠ ماكاينش سبام خدام على {target_uid}")
                return
            stop_spam(target_uid)
            _safe_send(tb, message.chat.id,
                f"⏹ جاري إيقاف السبام على {target_uid}...")
        except Exception as e:
            logger.exception(f"cmd_stp: {e}")
            _safe_send(tb, message.chat.id, f"❌ خطأ: {e}")

    # ========== /list ==========
    @tb.message_handler(commands=['list'])
    def cmd_list(message):
        chat_type = message.chat.type
        if chat_type == 'private':
            if not _is_allowed_user(message.from_user.id):
                _safe_send(tb, message.chat.id, "⛔ غير مصرح ليك")
                return
        else:
            if not _is_allowed_chat(message.chat.id, chat_type):
                _safe_send(tb, message.chat.id, "⛔ البوت ماشي مفتوح هنا")
                return

        try:
            from spam_manager import list_spams
            jobs = list_spams()
            if not jobs:
                _safe_send(tb, message.chat.id,
                    "📭 ماكاينش أهداف نشطة دابا")
                return
            lines = ["📋 الأهداف النشطة:\n"]
            now = time.time()
            for j in jobs:
                st = "🟢" if j["alive"] else "🔴"
                dur = int(now - j["started"])
                mins = dur // 60
                secs = dur % 60
                lines.append(
                    f"{st} الهدف: {j['uid']}\n"
                    f"   📦 الحجم: {j['size'] or 'عشوائي'}\n"
                    f"   🔁 الدورات: {j['cycles']}\n"
                    f"   👷 Workers: {j.get('workers', '?')}\n"
                    f"   ⏱ المدة: {mins}د {secs}ث\n"
                )
            _safe_send(tb, message.chat.id, "\n".join(lines))
        except Exception as e:
            logger.exception(f"cmd_list: {e}")
            _safe_send(tb, message.chat.id, f"❌ خطأ: {e}")

    # ========== /allow ==========
    @tb.message_handler(commands=['allow'])
    def cmd_allow(message):
        chat_type = message.chat.type
        try:
            parts = message.text.split()
            data = _load_allowed()

            # --- الحالة 1: /allow فـ مجموعة ---
            if chat_type in ('group', 'supergroup'):
                # تحقق: غير المطور ولا المسموحين
                if not _is_allowed_user(message.from_user.id):
                    _safe_send(tb, message.chat.id, "⛔ غير مصرح ليك")
                    return

                if len(parts) == 1:
                    # /allow فـ مجموعة → فتح المجموعة
                    if message.chat.id in data["groups"]:
                        _safe_send(tb, message.chat.id,
                            "⚠ المجموعة راه مفتوحة")
                        return
                    data["groups"].append(message.chat.id)
                    _save_allowed(data)
                    _safe_send(tb, message.chat.id,
                        f"✅ البوت مفتوح فـ هاد المجموعة\n"
                        f"🆔 Chat ID: {message.chat.id}")
                    return

                # /allow <id> فـ مجموعة → إضافة مستخدم
                if not parts[1].strip().isdigit():
                    _safe_send(tb, message.chat.id,
                        "❌ الاستعمال: /allow <user_id>")
                    return
                uid = int(parts[1].strip())
                if uid in data["users"]:
                    _safe_send(tb, message.chat.id,
                        f"⚠ المستخدم {uid} راه مسموح")
                    return
                data["users"].append(uid)
                _save_allowed(data)
                _safe_send(tb, message.chat.id,
                    f"✅ تمت إضافة المستخدم\n"
                    f"🆔 ID: {uid}")
                return

            # --- الحالة 2: /allow فـ الخاص ---
            if not _is_allowed_user(message.from_user.id):
                _safe_send(tb, message.chat.id, "⛔ غير مصرح ليك")
                return

            if len(parts) < 2 or not parts[1].strip().isdigit():
                _safe_send(tb, message.chat.id,
                    "❌ الاستعمال:\n"
                    "• /allow <user_id> — إضافة مستخدم\n"
                    "• /allow (فـ مجموعة) — فتح البوت فـ المجموعة\n"
                    "مثال: /allow 6090325559")
                return

            uid = int(parts[1].strip())
            if uid in data["users"]:
                _safe_send(tb, message.chat.id,
                    f"⚠ المستخدم {uid} راه مسموح")
                return
            data["users"].append(uid)
            _save_allowed(data)
            _safe_send(tb, message.chat.id,
                f"✅ تمت إضافة المستخدم\n"
                f"🆔 ID: {uid}\n"
                f"📋 المجموع: {len(data['users'])} مستخدم")

        except Exception as e:
            logger.exception(f"cmd_allow: {e}")
            _safe_send(tb, message.chat.id, f"❌ خطأ: {e}")

    # ========== /unallow ==========
    @tb.message_handler(commands=['unallow'])
    def cmd_unallow(message):
        chat_type = message.chat.type
        if chat_type == 'private':
            if not _is_allowed_user(message.from_user.id):
                _safe_send(tb, message.chat.id, "⛔ غير مصرح ليك")
                return
        else:
            if not _is_allowed_chat(message.chat.id, chat_type):
                _safe_send(tb, message.chat.id, "⛔ البوت ماشي مفتوح هنا")
                return

        try:
            parts = message.text.split()
            if len(parts) < 2 or not parts[1].strip().isdigit():
                _safe_send(tb, message.chat.id,
                    "❌ الاستعمال: /unallow <user_id>")
                return
            uid = int(parts[1].strip())
            data = _load_allowed()
            if uid not in data["users"]:
                _safe_send(tb, message.chat.id,
                    f"⚠ المستخدم {uid} ماشي مسموح")
                return
            data["users"].remove(uid)
            _save_allowed(data)
            _safe_send(tb, message.chat.id,
                f"✅ تم حذف المستخدم\n🆔 ID: {uid}")
        except Exception as e:
            logger.exception(f"cmd_unallow: {e}")
            _safe_send(tb, message.chat.id, f"❌ خطأ: {e}")

    # ========== /allowed ==========
    @tb.message_handler(commands=['allowed'])
    def cmd_allowed(message):
        if message.chat.type == 'private':
            if not _is_allowed_user(message.from_user.id):
                _safe_send(tb, message.chat.id, "⛔ غير مصرح ليك")
                return
        else:
            if not _is_allowed_chat(message.chat.id, message.chat.type):
                _safe_send(tb, message.chat.id, "⛔ البوت ماشي مفتوح هنا")
                return

        try:
            data = _load_allowed()
            lines = [f"📋 المسموحين ({BOT_NAME}):\n"]
            lines.append(f"👥 مستخدمين: {len(data['users'])}")
            for u in data["users"]:
                lines.append(f"   • {u}")
            lines.append(f"\n💬 مجموعات: {len(data['groups'])}")
            for g in data["groups"]:
                lines.append(f"   • {g}")
            lines.append(f"\n🌐 مفتوح للجميع: {'✅' if data['open_all'] else '❌'}")
            _safe_send(tb, message.chat.id, "\n".join(lines))
        except Exception as e:
            logger.exception(f"cmd_allowed: {e}")
            _safe_send(tb, message.chat.id, f"❌ خطأ: {e}")

    # ========== fallback ==========
    @tb.message_handler(func=lambda m: True)
    def fallback(message):
        if message.chat.type == 'private':
            if not _is_allowed_user(message.from_user.id):
                return
        else:
            if not _is_allowed_chat(message.chat.id, message.chat.type):
                return
        _safe_send(tb, message.chat.id,
            f"❓ أمر غير معروف\n"
            f"استعمل /start باش تشوف الأوامر")

    console.print(f'[bold green]🤖 {BOT_NAME} بدا (عربي، /spm /stp /list /allow)[/bold green]')
    console.print(f'[cyan]Token: {TELEGRAM_TOKEN[:20]}...{TELEGRAM_TOKEN[-6:]}[/cyan]')
    console.print(f'[cyan]Allowed: {_ALLOWED_RAW or "ALL"}[/cyan]')
    console.print(f'[cyan]Allowed file: {ALLOWED_FILE}[/cyan]')

    while True:
        try:
            tb.infinity_polling(timeout=30, long_polling_timeout=30)
            console.print('[yellow]Polling انتهى[/yellow]')
            break
        except KeyboardInterrupt:
            break
        except Exception as e:
            logger.error(f"Polling crashed: {e}. إعادة بعد 5 ثوان...")
            console.print(f'[red]Telegram polling crashed: {e}[/red]')
            time.sleep(5)
