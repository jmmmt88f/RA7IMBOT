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

from config import *
from worker import *
import worker as _worker

__all__ = ['handle_emote', 'handle_squad', 'handle_msg', 'handle_ghost',
           'handle_bots', 'handle_index']


@app.route('/emote', methods=['GET', 'POST'])
def handle_emote():
    t0 = time.time()
    data = request.get_json(silent=True) or request.form.to_dict() if request.method == 'POST' else request.args.to_dict()
    teamcode = (data.get('teamcode') or '').strip()
    uids_raw = data.get('uids') or data.get('uid') or ''
    emote_raw = data.get('emote_id')
    if not teamcode or len(teamcode) < 4:
        return (jsonify({'success': False, 'error': 'Invalid teamcode'}), 400)
    if not uids_raw:
        return (jsonify({'success': False, 'error': 'Missing uids'}), 400)
    if emote_raw is None or str(emote_raw).strip() == '':
        return (jsonify({'success': False, 'error': 'Missing emote_id'}), 400)
    uids = [u.strip() for u in str(uids_raw).split(',') if u.strip().isdigit()]
    if not uids:
        return (jsonify({'success': False, 'error': 'No valid uids'}), 400)
    try:
        emote_id = int(str(emote_raw).strip())
    except (ValueError, TypeError):
        return (jsonify({'success': False, 'error': 'Invalid emote_id (must be integer)'}), 400)
    got = acquire_bots(1, timeout=35)
    if not got:
        return (jsonify({'success': False, 'error': 'No bots available after wake wait'}), 503)
    bot = got[0]
    try:
        ok, msg = bot.emote_op(teamcode, uids, emote_id)
        dur = int((time.time() - t0) * 1000)
        if ok:
            return (jsonify({'success': True, 'message': 'Emote sent', 'teamcode': teamcode,
                             'uids': uids, 'emote_id': emote_id, 'bot': bot.name,
                             'equipped': bot.equipped, 'duration_ms': dur}), 200)
        return (jsonify({'success': False, 'error': msg, 'bot': bot.name, 'duration_ms': dur}), 500)
    finally:
        if bot.connected and bot.alive:
            bot_queue.put(bot)


@app.route('/<int:size>', methods=['GET', 'POST'])
def handle_squad(size):
    if size not in [2, 3, 4, 5, 6]:
        return (jsonify({'success': False, 'error': 'Invalid size. Must be 2, 3, 4, 5, or 6'}), 400)
    t0 = time.time()
    data = request.get_json(silent=True) or request.form.to_dict() if request.method == 'POST' else request.args.to_dict()
    uid_raw = data.get('uid') or data.get('target_uid')
    if not uid_raw or not str(uid_raw).strip().isdigit():
        return (jsonify({'success': False, 'error': 'Missing or invalid uid'}), 400)
    target_uid = str(uid_raw).strip()
    got = acquire_bots(1, timeout=30)
    if not got:
        return (jsonify({'success': False, 'error': 'No bots available after wake wait'}), 503)
    bot = got[0]
    try:
        ok, msg = bot.squad_operation(size, target_uid)
        dur = int((time.time() - t0) * 1000)
        if ok:
            return (jsonify({'success': True, 'message': f'Squad size {size} created',
                             'target_uid': target_uid, 'size': size, 'bot': bot.name,
                             'duration_ms': dur}), 200)
        return (jsonify({'success': False, 'error': msg, 'bot': bot.name, 'duration_ms': dur}), 500)
    finally:
        if bot.connected and bot.alive:
            bot_queue.put(bot)


@app.route('/msg', methods=['GET', 'POST'])
def handle_msg():
    t0 = time.time()
    data = request.get_json(silent=True) or request.form.to_dict() if request.method == 'POST' else request.args.to_dict()
    teamcode = (data.get('teamcode') or '').strip()
    message = (data.get('message') or data.get('msg') or '').strip()
    count_raw = data.get('count', 50)
    if not teamcode or len(teamcode) < 4:
        return (jsonify({'success': False, 'error': 'Invalid teamcode'}), 400)
    if not message:
        return (jsonify({'success': False, 'error': 'Missing message'}), 400)
    try:
        count = int(count_raw)
    except:
        count = 50
    if count < 1 or count > 300:
        count = 50
    bots = acquire_bots(3, timeout=30)
    try:
        if not bots:
            return (jsonify({'success': False, 'error': 'No bots available after wake wait'}), 503)
        controller = bots[0]
        info = controller.get_squad_info(teamcode)
        if not info:
            try:
                controller.reconnect_game()
            except:
                pass
            for b in bots:
                try:
                    if b.connected and b.alive:
                        bot_queue.put(b)
                except:
                    pass
            return (jsonify({'success': False, 'error': 'Failed to get squad info',
                             'bot': controller.name,
                             'duration_ms': int((time.time() - t0) * 1000)}), 500)
        team_id = info['team_id']
        sq = info['sq']
        results = [0] * len(bots)

        def run_flood(idx, b):
            results[idx] = b.msg_operation(team_id, sq, message, count)
        threads = []
        for i, b in enumerate(bots):
            t = threading.Thread(target=run_flood, args=(i, b))
            threads.append(t)
            t.start()
            time.sleep(0.15)
        for t in threads:
            t.join(timeout=180)
        total = sum(results)
        dur = int((time.time() - t0) * 1000)
        if total > 0:
            return (jsonify({'success': True, 'message': f'Sent {total} messages',
                             'team_id': team_id, 'sq': sq, 'sent': total,
                             'bots_used': len(bots), 'per_bot': results,
                             'duration_ms': dur}), 200)
        return (jsonify({'success': False, 'error': 'No messages sent',
                         'team_id': team_id, 'sq': sq, 'per_bot': results,
                         'duration_ms': dur}), 500)
    finally:
        for b in bots:
            try:
                if b.connected and b.alive:
                    bot_queue.put(b)
            except:
                pass


@app.route('/ghost', methods=['GET', 'POST'])
def handle_ghost():
    t0 = time.time()
    data = request.get_json(silent=True) or request.form.to_dict() if request.method == 'POST' else request.args.to_dict()
    teamcode = (data.get('teamcode') or '').strip()
    names_input = (data.get('names') or data.get('name') or '').strip()
    if not teamcode or len(teamcode) < 4:
        return (jsonify({'success': False, 'error': 'Invalid teamcode'}), 400)
    if not names_input:
        return (jsonify({'success': False, 'error': 'Missing names'}), 400)
    bots = acquire_bots(4, timeout=30)
    try:
        if not bots:
            return (jsonify({'success': False, 'error': 'No bots available after wake wait'}), 503)
        controller = bots[0]
        info = controller.get_squad_info(teamcode)
        if not info:
            try:
                controller.reconnect_game()
            except:
                pass
            for b in bots:
                try:
                    if b.connected and b.alive:
                        bot_queue.put(b)
                except:
                    pass
            return (jsonify({'success': False, 'error': 'Failed to get squad info',
                             'bot': controller.name,
                             'duration_ms': int((time.time() - t0) * 1000)}), 500)
        team_id = info['team_id']
        sq = info.get('sq_ghost') or info.get('sq') or '1'
        names_list = [n.strip() for n in names_input.split(',') if n.strip()]
        if not names_list:
            return (jsonify({'success': False, 'error': 'Invalid names'}), 400)
        while len(names_list) < len(bots):
            names_list.append(names_list[-1])
        names_list = names_list[:len(bots)]
        results = [False] * len(bots)

        def run_ghost(idx, b, nm):
            results[idx] = b.ghost_operation(team_id, nm, sq)
        threads = []
        for i, b in enumerate(bots):
            t = threading.Thread(target=run_ghost, args=(i, b, names_list[i]))
            threads.append(t)
            t.start()
        for t in threads:
            t.join(timeout=20)
        sent = sum((1 for r in results if r))
        dur = int((time.time() - t0) * 1000)
        if sent > 0:
            return (jsonify({'success': True, 'message': f'Sent {sent} ghost(s)',
                             'team_id': team_id, 'sent': sent, 'names': names_list,
                             'bots_used': len(bots), 'duration_ms': dur}), 200)
        return (jsonify({'success': False, 'error': 'No ghosts sent',
                         'team_id': team_id, 'duration_ms': dur}), 500)
    finally:
        for b in bots:
            try:
                if b.connected and b.alive:
                    bot_queue.put(b)
            except:
                pass


@app.route('/bots')
@app.route('/warm')
def handle_bots():
    try:
        wait_s = float(request.args.get('wait', os.environ.get('FF_BOTS_WAIT_SECONDS', '35')))
    except Exception:
        wait_s = 35.0
    wait_s = max(0.0, min(wait_s, 50.0))
    deadline = time.time() + max(0.0, wait_s)
    while time.time() < deadline:
        with lock:
            ready = len(bots_registry)
            configured = _worker.CONFIGURED_BOT_COUNT
        if configured and ready >= configured:
            break
        time.sleep(0.5)
    with lock:
        bots = [{'uid': b['uid'], 'name': b['name'], 'connected': b['bot'].connected,
                 'equipped': b['bot'].equipped, 'alive': b['bot'].alive} for b in bots_registry]
        configured = _worker.CONFIGURED_BOT_COUNT
    online = sum((1 for b in bots if b['connected'] and b['alive']))
    return jsonify({'bots': bots, 'configured': configured, 'online': online,
                    'serverless': True,
                    'note': 'Vercel functions are ephemeral; bot TCP connections do not persist between invocations.'})


@app.route('/')
def handle_index():
    return jsonify({'endpoints': {'/emote': 'params: teamcode, uids (comma-separated), emote_id',
                                 '/2 /3 /4 /5 /6': 'params: uid (target), creates squad of that size',
                                 '/msg': 'params: teamcode, message, count (default 50, max 300)',
                                 '/ghost': 'params: teamcode, names (comma-separated)'},
                    'credits': 'Telegram: KiraDevX', 'refresh_interval_hours': 6})