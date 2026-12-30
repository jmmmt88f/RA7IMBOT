# spam_manager.py — Spam loop using online bots (no target password needed)
import time
import random
import threading
from config import (
    console, lock, bot_queue, bots_registry,
    SPAM_CYCLE_DELAY, SPAM_MAX_CYCLES, SPAM_SIZE_MIN, SPAM_SIZE_MAX,
)

_spam_jobs = {}
_spam_lock = threading.Lock()


def is_spamming(uid):
    with _spam_lock:
        job = _spam_jobs.get(uid)
        return bool(job and job["thread"].is_alive())


def list_spams():
    with _spam_lock:
        return [
            {
                "uid": uid,
                "size": j["size"],
                "cycles": j["cycles"],
                "started": j["started"],
                "alive": j["thread"].is_alive(),
            }
            for uid, j in _spam_jobs.items()
        ]


def stop_spam(uid):
    with _spam_lock:
        job = _spam_jobs.get(uid)
        if not job:
            return False
        job["stop"].set()
        return True


def stop_all_spams():
    with _spam_lock:
        for job in _spam_jobs.values():
            job["stop"].set()
        return len(_spam_jobs)


def _get_online_bots():
    with lock:
        return [
            b for b in bots_registry
            if b['bot'].connected and b['bot'].alive
        ]


def _spam_loop(target_uid, size, stop_event, job):
    console.print(
        f"[bold yellow]▶ SPAM START[/bold yellow] "
        f"target={target_uid} size={size or 'rand'}"
    )

    while not stop_event.is_set():
        if SPAM_MAX_CYCLES and job["cycles"] >= SPAM_MAX_CYCLES:
            console.print(f"[cyan]■ reached max cycles ({SPAM_MAX_CYCLES})[/cyan]")
            break

        bots = _get_online_bots()
        if not bots:
            console.print("[red]✗ no online bots — waiting...[/red]")
            stop_event.wait(5)
            continue

        sz = size if size else random.randint(SPAM_SIZE_MIN, SPAM_SIZE_MAX)
        t0 = time.time()
        ok, msg = False, "no bot tried"
        bot_name = "—"
        tried = []

        for _ in range(min(3, len(bots))):
            candidates = [b for b in bots if b['uid'] not in tried]
            if not candidates:
                break
            chosen = random.choice(candidates)
            tried.append(chosen['uid'])
            bot = chosen['bot']
            bot_name = chosen.get('name', 'bot')
            try:
                ok, msg = bot.squad_operation(sz, target_uid)
            except Exception as e:
                ok, msg = False, f"exc: {e}"
            if ok:
                break
            console.print(f"[yellow]↻ retry[/yellow] {bot_name} failed: {msg}")

        dur = time.time() - t0

        if ok:
            job["cycles"] += 1
            n = job["cycles"]
            console.print(
                f"[green]✓[/green] cycle #{n} "
                f"squad({sz}) → {target_uid} via {bot_name} [{dur:.2f}s]"
            )
        else:
            console.print(
                f"[red]✗[/red] cycle failed → {target_uid}: {msg} [{dur:.2f}s]"
            )

        if SPAM_CYCLE_DELAY > 0:
            stop_event.wait(SPAM_CYCLE_DELAY)

    console.print(
        f"[bold cyan]■ SPAM STOP[/bold cyan] target={target_uid} cycles={job['cycles']}"
    )


def start_spam(target_uid, size=None):
    target_uid = str(target_uid).strip()
    if not target_uid.isdigit():
        return False, "UID غير صالح"
    if size is not None:
        try:
            size = int(size)
        except Exception:
            return False, "الحجم غير صالح"
        if size < SPAM_SIZE_MIN or size > SPAM_SIZE_MAX:
            return False, f"الحجم خاصو يكون بين {SPAM_SIZE_MIN} و {SPAM_SIZE_MAX}"

    bots = _get_online_bots()
    if not bots:
        return False, "ماكاينش بوتات متصلة دابا — تسنى شوية"

    with _spam_lock:
        existing = _spam_jobs.get(target_uid)
        if existing and existing["thread"].is_alive():
            return False, f"الهدف {target_uid} راه خدام عليه السبام"
        stop_event = threading.Event()
        job = {
            "thread": None,
            "stop": stop_event,
            "size": size,
            "started": time.time(),
            "cycles": 0,
        }
        t = threading.Thread(
            target=_spam_loop,
            args=(target_uid, size, stop_event, job),
            daemon=True,
            name=f"spam-{target_uid}",
        )
        job["thread"] = t
        _spam_jobs[target_uid] = job
        t.start()
        return True, f"بدا السبام على {target_uid} (بوتات متصلة: {len(bots)})"