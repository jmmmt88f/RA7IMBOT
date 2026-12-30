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
from codec import *
from packets import *
from payload import *
from auth import *

__all__ = ['xCLF']


class xCLF:

    def __init__(self, uid, pw, reg='ME'):
        self.uid, self.pw, self.reg = (uid, pw, reg)
        self.name, self.aid, self.jwt = (f'Bot-{uid[-4:]}', None, None)
        self.key = self.iv = self.ts = self.auth = self.online_addr = None
        self.game_sock, self.op_lock, self.connected = (None, threading.Lock(), False)
        self.equipped = False
        self.whisper_addr = None
        self.whisper_sock = None
        self.alive = True
        self.login_step = None
        self.last_error = None
        self.error_kind = None

    def login(self):
        self.login_step = 'oauth'
        self.last_error = None
        self.error_kind = None

        a, err, kind = garena_oauth(self.uid, self.pw)
        if not a:
            self.last_error = err or 'OAuth failed'
            self.error_kind = kind or 'network'
            return False
        oid, at = a.get('open_id'), a.get('access_token')
        if not oid or not at:
            self.last_error = 'OAuth: توكن ناقص'
            self.error_kind = 'auth'
            return False

        self.login_step = 'major_login'
        _did = f'Google|{uuid.uuid4()}'
        _cip = f'{random.randint(103,223)}.{random.randint(10,250)}.{random.randint(10,250)}.{random.randint(10,250)}'
        p = build_login_payload(oid, at, VER, device_id=_did, client_ip=_cip)
        p_gld = build_login_payload(oid, at, VER, gld=True, device_id=_did, client_ip=_cip)
        lg = call_major_login(p, OB, LOGIN + '/')
        if not lg:
            self.last_error = 'MajorLogin: فشل الطلب (شبكة)'
            self.error_kind = 'network'
            return False
        f = parse_major_login_response(lg)
        if not f:
            self.last_error = 'MajorLogin: رد غير متوقع (الحساب ربما محظور)'
            self.error_kind = 'auth'
            return False

        try:
            _v = f[8][0]
            if isinstance(_v, (bytes, bytearray)):
                jt = _v.decode('utf-8')
            elif isinstance(_v, str):
                jt = _v
            else:
                raise Exception(f"unexpected type: {type(_v).__name__}")
            dj = pyjwt.decode(jt, options={'verify_signature': False})
            aid = int(dj.get('account_id'))
            ts = int(f[21][0]) if 21 in f else int(time.time()) * 1000000000
            try:
                ak, aiv = bytes(f[22][0]), bytes(f[23][0])
                if len(ak) != 16 or len(aiv) != 16:
                    raise Exception()
            except Exception:
                ak, aiv = Key, Iv
            gl = f[10][0].decode() if 10 in f else LOGIN + '/'
        except Exception as e:
            self.last_error = f'MajorLogin parse: {e}'
            self.error_kind = 'auth'
            return False

        self.login_step = 'emote_check'
        self.equipped = is_emote_equipped(jt)

        self.login_step = 'ping'
        try:
            ping_login()
        except Exception:
            pass

        self.login_step = 'login_data'
        d = get_login_data(p_gld, jt, CLIENT + '/')
        if not d and gl.rstrip('/') != CLIENT.rstrip('/'):
            d = get_login_data(p_gld, jt, gl)
        if not d:
            self.last_error = 'GetLoginData: فشل الطلب (شبكة)'
            self.error_kind = 'network'
            return False

        g = parse_login_data_response(d, ak, aiv)
        if not g:
            self.last_error = 'GetLoginData: رد غير متوقع'
            self.error_kind = 'network'
            return False

        nm = lv = oi = None
        if 4 in g:
            try: nm = g[4][0].decode('utf-8')
            except Exception: pass
        if 1 in g:
            try: lv = g[1][0]
            except Exception: pass
        if 14 in g:
            try: oi = g[14][0].decode()
            except Exception: pass
        if 32 in g:
            try: self.whisper_addr = g[32][0].decode()
            except Exception: pass

        self.jwt, self.aid = jt, aid
        self.key, self.iv, self.ts = ak, aiv, ts
        self.name = nm or f'Bot-{self.uid[-4:]}'
        self.online_addr = oi
        _wm = 0
        try:
            if f.get(26, [0])[0] and oi:
                _h, _p = oi.rsplit(':', 1)
                _wm = calc_init_watermark(_h, int(_p), f[27][0])
        except Exception:
            _wm = 0
        self.auth = build_auth(aid, jt, ts, ak, aiv, self.reg, _wm)
        self.login_step = 'ready'
        return True

    def connect_game(self):
        if not self.alive:
            return False
        if not self.online_addr:
            return False
        try:
            ip, port = parse_addr(self.online_addr)
            if not ip or not port:
                return False
            s = socket.create_connection((ip, port), timeout=10)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            s.settimeout(10)
            s.send(bytes.fromhex(self.auth))
            self.game_sock, self.connected = (s, True)
            return True
        except Exception as e:
            with lock:
                console.print(f'ErORr ¦ {e}')
            self.connected = False
            return False

    def reconnect_game(self):
        if not self.alive:
            return False
        try:
            if self.game_sock:
                self.game_sock.close()
        except:
            pass
        self.game_sock, self.connected = (None, False)
        return self.connect_game()

    def _exit_room(self):
        try:
            if self.connected and self.game_sock:
                self.game_sock.send(exit_room_packet('000000', self.key, self.iv))
        except:
            pass

    def _force_exit_squad(self):
        if not self.game_sock:
            return
        try:
            self.game_sock.send(exit_room_packet('000000', self.key, self.iv))
            time.sleep(0.5)
        except Exception:
            pass

    def _recv_framed(self, timeout=5):
        if not self.game_sock:
            return None
        buf = getattr(self, '_rx_buf', b'')
        deadline = time.time() + timeout
        try:
            self.game_sock.settimeout(0.5)
        except Exception:
            pass
        while time.time() < deadline:
            while len(buf) >= 5:
                ln = int.from_bytes(buf[2:5], 'big')
                if ln <= 0 or ln > 200000:
                    buf = buf[1:]
                    continue
                if len(buf) < 5 + ln:
                    break
                hdr = buf[:2].hex()
                payload = buf[5:5 + ln]
                buf = buf[5 + ln:]
                self._rx_buf = buf
                if payload[:1] == b'\x08':
                    return (hdr, ProtoCodec.dec(payload))
                return (hdr, {})
            try:
                chunk = self.game_sock.recv(65536)
                if not chunk:
                    self.connected = False
                    return None
                buf += chunk
            except socket.timeout:
                continue
            except Exception:
                self.connected = False
                return None
        self._rx_buf = buf
        return None

    def _wait_type(self, wanted, timeout=6):
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = self._recv_framed(timeout=max(0.5, deadline - time.time()))
            if not r:
                return None
            hdr, f = r
            t = f.get(4, [None])[0] if f else None
            if t in wanted:
                return f
        return None

    def _fresh_game(self):
        self._rx_buf = b''
        return self.reconnect_game()

    def emote_op(self, teamcode, uids, emote_id):
        with self.op_lock:
            for attempt in range(2):
                try:
                    if not self._fresh_game():
                        return (False, 'Connection failed')
                    self.game_sock.send(join_squad_packet(teamcode, self.key, self.iv))
                    if not self._wait_type({6, 8}, timeout=8):
                        if attempt == 0:
                            continue
                        return (False, 'Join squad not confirmed by server')
                    for uid in uids:
                        pkt = emote_packet(uid, emote_id, self.key, self.iv)
                        if pkt:
                            self.game_sock.send(pkt)
                            time.sleep(0.15)
                    time.sleep(0.35)
                    self.game_sock.send(exit_room_packet('000000', self.key, self.iv))
                    return (True, 'OK')
                except Exception as e:
                    if attempt == 0:
                        self.reconnect_game()
                        continue
                    self.connected = False
                    return (False, f'Send error: {e}')
        return (False, 'Unknown')

    def squad_operation(self, size, target_uid):
        with self.op_lock:
            for attempt in range(2):
                try:
                    if not self._fresh_game():
                        return (False, 'Connection failed')
                    self.game_sock.send(open_squad_packet(self.key, self.iv, self.reg))
                    if not self._wait_type({1}, timeout=8):
                        if attempt == 0:
                            continue
                        return (False, 'Squad create not confirmed by server')
                    self.game_sock.send(change_squad_packet(size, target_uid, self.key, self.iv, self.reg))
                    self._wait_type({18}, timeout=5)
                    self.game_sock.send(send_invite_packet(size, target_uid, self.key, self.iv, self.reg))
                    if not self._wait_type({2}, timeout=8):
                        if attempt == 0:
                            continue
                        return (False, 'Invite not confirmed by server')
                    exit_pkt = exit_room_packet('000000', self.key, self.iv)
                    hold_until = time.time() + SPAM_SQUAD_HOLD
                    while time.time() < hold_until:
                        self._recv_framed(timeout=2)
                    self.game_sock.send(exit_pkt)
                    return (True, 'OK')
                except Exception as e:
                    if attempt == 0:
                        self.reconnect_game()
                        continue
                    self.connected = False
                    return (False, f'Send error: {e}')
        return (False, 'Unknown')

    def get_squad_info(self, teamcode):
        for attempt in range(3):
            if not self.alive:
                return None
            if not self.connected or not self.game_sock:
                if not self.connect_game():
                    if attempt < 2:
                        continue
                    return None
            try:
                old = self.game_sock.gettimeout()
            except:
                old = 10
            info = None
            joined = False
            try:
                self.game_sock.settimeout(0.5)
                try:
                    self.game_sock.send(join_squad_packet(teamcode, self.key, self.iv))
                    joined = True
                except Exception:
                    try:
                        self.reconnect_game()
                    except:
                        pass
                    if attempt < 2:
                        continue
                    return None
                deadline = time.time() + 6
                while time.time() < deadline:
                    try:
                        chunk = self.game_sock.recv(8192)
                        if not chunk:
                            break
                        hx = chunk.hex()
                        if len(hx) >= 4 and hx[:4] == '0500' and (len(hx) > 30):
                            result = parse_squad_response(hx[10:])
                            if result:
                                info = result
                                break
                    except socket.timeout:
                        continue
                    except Exception:
                        break
            finally:
                if joined:
                    self._force_exit_squad()
                try:
                    self.game_sock.settimeout(old if old else 10)
                except:
                    pass
            if info:
                return info
            try:
                self.reconnect_game()
            except:
                pass
        return None

    def connect_whisper(self):
        if not self.alive:
            return False
        if not self.whisper_addr or not self.jwt or (not self.aid):
            return False
        try:
            ip, port = parse_addr(self.whisper_addr)
            if not ip or not port:
                return False
            s = socket.create_connection((ip, port), timeout=10)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            s.settimeout(15)
            token = build_chat_token(self.aid, self.jwt, self.ts, self.key, self.iv)
            s.send(bytes.fromhex(token))
            time.sleep(0.8)
            try:
                resp = s.recv(1024)
                if resp and resp.hex() == '0b00000004100b200b':
                    s.close()
                    return False
            except:
                pass
            self.whisper_sock = s
            return True
        except Exception:
            return False

    def close_whisper(self):
        try:
            if self.whisper_sock:
                self.whisper_sock.close()
        except:
            pass
        self.whisper_sock = None

    def msg_operation(self, team_id, sq, message, count=50):
        try:
            if not self.connect_whisper():
                return 0
            stop_ka = threading.Event()

            def whisper_keepalive():
                ka = bytes.fromhex('0215')
                while not stop_ka.is_set():
                    time.sleep(8)
                    if stop_ka.is_set():
                        break
                    try:
                        if self.whisper_sock:
                            self.whisper_sock.send(ka)
                    except:
                        break
            ka_thread = threading.Thread(target=whisper_keepalive, daemon=True)
            ka_thread.start()
            sent = 0
            try:
                self.whisper_sock.send(open_chat_packet(team_id, sq, self.key, self.iv))
                time.sleep(1.0)
                for _ in range(count):
                    try:
                        pkt = message_packet(f'[b][c][{random_color()}]{message}', team_id, self.key, self.iv)
                        self.whisper_sock.send(pkt)
                        sent += 1
                        time.sleep(0.3)
                    except:
                        break
                time.sleep(1.0)
                return sent
            finally:
                stop_ka.set()
                self.close_whisper()
        except:
            self.close_whisper()
            return 0

    def ghost_operation(self, team_id, name, sq):
        for attempt in range(2):
            try:
                if not self._fresh_game():
                    if attempt == 0:
                        continue
                    self._exit_room()
                    return False
                pkt = ghost_packet(team_id, name, sq, self.key, self.iv)
                self.game_sock.send(pkt)
                time.sleep(0.2)
                return True
            except Exception:
                self.reconnect_game()
        self._exit_room()
        return False