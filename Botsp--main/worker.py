# @KiraDevX
# @zox_z7

import os, sys, time, socket, random, threading, uuid, json, re
import requests, urllib3, jwt as pyjwt
from rich.console import Console
from cfonts import render
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from queue import Queue, Empty
from flask import Flask, request, jsonify

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from pathlib import Path
from config import *
from client import *

__all__ = ['_remove_bot_from_queue', 'bot_worker', 'CONFIGURED_BOT_COUNT',
           'load_bot_accounts', 'acquire_bots', 'release_bots',
           'stop_bot_worker', 'is_worker_active',
           'get_worker_state', 'clear_worker_state']

_active_workers = set()
_stop_events = {}
_worker_state = {}
MAX_LOGIN_ATTEMPTS = 3


def is_worker_active(uid):
    return uid in _active_workers


def get_worker_state(uid):
    return _worker_state.get(uid)


def clear_worker_state(uid):
    _worker_state.pop(uid, None)


def _set_state(uid, **kw):
    st = _worker_state.setdefault(uid, {})
    st.update(kw)
    st['updated'] = time.time()


def _get_stop_event(uid):
    ev = _stop_events.get(uid)
    if ev is None:
        ev = threading.Event()
        _stop_events[uid] = ev
    return ev


def stop_bot_worker(uid):
    ev = _stop_events.get(uid)
    if ev:
        ev.set()
    with lock:
        for b in bots_registry:
            if b['uid'] == uid:
                b['bot'].alive = False
                b['bot'].connected = False
                break
    return True


def _remove_bot_from_queue(target):
    items = []
    try:
        while True:
            try:
                item = bot_queue.get_nowait()
                if item is not target:
                    items.append(item)
            except Empty:
                break
    except Exception:
        pass
    finally:
        for item in items:
            bot_queue.put(item)


def bot_worker(uid, pw, reg):
    if uid in _active_workers:
        return
    _active_workers.add(uid)
    stop_event = _get_stop_event(uid)
    _set_state(uid, state='idle', step='starting', error=None,
               permanent=False, attempts=0)
    attempts = 0
    try:
        while not stop_event.is_set():
            attempts += 1
            _set_state(uid, state='logging_in', step='oauth',
                       attempts=attempts, error=None, permanent=False)

            bot = None
            start_time = time.time()
            monitor_stop = threading.Event()
            try:
                bot = xCLF(uid, pw, reg)

                def _mon():
                    while not monitor_stop.is_set():
                        step = getattr(bot, 'login_step', None)
                        if step:
                            _set_state(uid, state='logging_in', step=step)
                        monitor_stop.wait(0.5)
                threading.Thread(target=_mon, daemon=True).start()

                try:
                    ok = bot.login()
                finally:
                    monitor_stop.set()

                if not ok:
                    err = getattr(bot, 'last_error', None) or 'login failed'
                    step = getattr(bot, 'login_step', None) or '?'
                    kind = getattr(bot, 'error_kind', None)
                    console.print(f'[red]LoGiN fAiL ¦ {uid} | step={step} | {err}[/red]')
                    _set_state(uid, state='failed', step=step, error=err)
                    if stop_event.is_set():
                        break
                    if kind == 'auth':
                        _set_state(uid, state='failed', step=step,
                                   error=f'{err} (توقف نهائي — بيانات خاطئة أو حساب محظور)',
                                   permanent=True)
                        break
                    if attempts >= MAX_LOGIN_ATTEMPTS:
                        _set_state(uid, state='failed', step=step,
                                   error=f'{err} (تجاوز {MAX_LOGIN_ATTEMPTS} محاولات)',
                                   permanent=True)
                        break
                    stop_event.wait(15)
                    continue

                _set_state(uid, state='connecting', step='connect_game')
                if not bot.connect_game():
                    err = 'connect_game فشل'
                    console.print(f'[red]CoNnEcT fAiL ¦ {uid}[/red]')
                    _set_state(uid, state='failed', step='connect_game', error=err)
                    if stop_event.is_set():
                        break
                    if attempts >= MAX_LOGIN_ATTEMPTS:
                        _set_state(uid, state='failed', step='connect_game',
                                   error=f'{err} (تجاوز المحاولات)', permanent=True)
                        break
                    stop_event.wait(15)
                    continue

                _set_state(uid, state='online', step='ready', error=None)
                with lock:
                    console.print(f'OnLiNe ¦ {uid} | AID: {bot.aid}')
                    bots_registry[:] = [b for b in bots_registry if b['uid'] != uid]
                    bots_registry.append({
                        'uid': uid,
                        'aid': bot.aid,
                        'name': bot.name,
                        'bot': bot
                    })
                bot_queue.put(bot)

                restart = False
                while True:
                    stop_event.wait(25)
                    if stop_event.is_set():
                        restart = True
                        break
                    if time.time() - start_time >= 6 * 3600:
                        restart = True
                        break
                    if not bot.connected:
                        _set_state(uid, state='reconnecting', step='reconnect')
                        _remove_bot_from_queue(bot)
                        if bot.reconnect_game():
                            _set_state(uid, state='online', step='ready')
                            bot_queue.put(bot)
                        else:
                            restart = True
                            break

                with lock:
                    if restart and not stop_event.is_set():
                        console.print(f'ReFrEsH ¦ {uid}')
                    bots_registry[:] = [b for b in bots_registry if b['uid'] != uid]
                bot.alive = False
                bot.connected = False
                _remove_bot_from_queue(bot)
                for attr in ('game_sock', 'whisper_sock'):
                    try:
                        s = getattr(bot, attr, None)
                        if s:
                            s.close()
                    except Exception:
                        pass
                if restart and not stop_event.is_set():
                    stop_event.wait(1)
            except Exception as e:
                import traceback
                console.print(f'[red]WoRkEr Ex ¦ {uid}: {e}[/red]')
                traceback.print_exc()
                _set_state(uid, state='failed', step='exception', error=str(e))
                if bot:
                    bot.alive = False
                    bot.connected = False
                    try:
                        _remove_bot_from_queue(bot)
                    except:
                        pass
                    try:
                        if bot.game_sock:
                            bot.game_sock.close()
                    except:
                        pass
                    with lock:
                        bots_registry[:] = [b for b in bots_registry if b['uid'] != uid]
                if stop_event.is_set():
                    break
                stop_event.wait(10)
    finally:
        _active_workers.discard(uid)
        _stop_events.pop(uid, None)
        console.print(f'[cyan]Worker stopped for {uid}[/cyan]')


CONFIGURED_BOT_COUNT = 0


def _decode_file(raw: bytes) -> str:
    for enc in ('utf-8-sig', 'utf-8', 'latin-1'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='ignore')


def _find_account_file():
    candidates = [
        Path(__file__).with_name('account.txt'),
        Path.cwd() / 'account.txt',
        Path(__file__).parent / 'account.txt',
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def load_bot_accounts():
    global CONFIGURED_BOT_COUNT
    accounts = []
    path = _find_account_file()
    if not path:
        console.print('[yellow]⚠ account.txt ماكاينش فـ أي مسار معروف[/yellow]')
        console.print(f'[yellow]   حط account.txt فـ: {Path(__file__).parent}[/yellow]')
        CONFIGURED_BOT_COUNT = 0
        return accounts

    console.print(f'[cyan]📂 قراءة الحسابات من: {path}[/cyan]')

    raw = path.read_bytes()
    text = _decode_file(raw)
    text = text.replace('\r\n', '\n').replace('\r', '\n')

    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#') or line.startswith('//'):
            continue
        if ':' not in line:
            console.print(f'[yellow]⚠ سطر {i} بلا ":" — تجاهل: {line[:30]}[/yellow]')
            continue
        uid, pw = line.split(':', 1)
        uid, pw = uid.strip(), pw.strip()
        if not uid.isdigit():
            console.print(f'[yellow]⚠ سطر {i} UID ماشي أرقام — تجاهل: {uid[:20]}[/yellow]')
            continue
        if not pw:
            console.print(f'[yellow]⚠ سطر {i} باسورد فارغ — تجاهل: {uid}[/yellow]')
            continue
        accounts.append((uid, pw))

    CONFIGURED_BOT_COUNT = len(accounts)
    console.print(f'[green]✓ تحميل {len(accounts)} حساب[/green]')
    return accounts


def acquire_bots(count=1, timeout=35):
    deadline = time.time() + max(1.0, timeout)
    bots = []
    while len(bots) < count:
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        wait = remaining if not bots else min(3.0, remaining)
        try:
            bot = bot_queue.get(timeout=wait)
        except Empty:
            break
        if not (bot.connected and bot.alive):
            try:
                bot.reconnect_game()
            except Exception:
                pass
        if bot.connected and bot.alive:
            bots.append(bot)
    return bots


def release_bots(bots):
    for b in bots:
        try:
            if b.connected and b.alive:
                bot_queue.put(b)
        except Exception:
            pass