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

__all__ = ['parse_addr', 'build_login_payload', 'parse_major_login_response',
           'parse_login_data_response', 'is_emote_equipped', 'parse_squad_response']


def parse_addr(addr):
    if not addr:
        return (None, None)
    if ':' not in addr:
        return (None, None)
    ip, port = addr.rsplit(':', 1)
    try:
        port = int(port)
    except:
        return (None, None)
    return (ip, port)


def build_login_payload(oid, at, cv, gld=False, device_id=None, client_ip=None):
    f = {3: time.strftime('%Y-%m-%d %H:%M:%S'), 4: 'free fire', 5: 1, 7: cv,
         8: 'Android OS 9 / API-28 (PQ3A.190605.09022056/3793265)', 9: 'Handheld',
         10: 'Verizon', 11: 'WIFI', 12: 1280, 13: 720, 14: '240',
         15: 'x86-64 SSE3 SSE4.1 SSE4.2 AVX | 2865 | 4', 16: 7971,
         17: 'Adreno (TM) 750', 18: 'OpenGL ES 3.1 v1',
         19: device_id or f'Google|{uuid.uuid4()}',
         20: client_ip or f'{random.randint(103, 223)}.{random.randint(10, 250)}.{random.randint(10, 250)}.{random.randint(10, 250)}',
         21: 'en', 22: oid, 23: '4', 24: 'Handheld', 25: 'Xiaomi 2210132C',
         26: 'ME', 29: at, 30: 1, 41: 'Verizon', 42: 'WIFI', 57: FIELD_57,
         60: 51606, 61: 48000, 62: 2519, 63: 726, 64: 24030, 65: 28234,
         66: 50282, 67: 51606, 73: 2, 74: FIELD_74, 76: 1, 77: FIELD_77,
         78: 3, 79: 2, 81: '64', 83: '2019121489', 85: 3, 86: 'OpenGLES2',
         87: 4095, 88: 4, 92: 7210, 93: 'android', 94: FIELD_94,
         95: 21111207, 96: '{"cur_rate":null,"support_etc2":false}', 97: 1,
         99: '0' if gld else '4', 100: '4', 102: bytes.fromhex(FIELD_102_HEX),
         104: 43321, 105: 1, 106: FIELD_106, 107: FIELD_107,
         108: bytes.fromhex(FIELD_108_HEX)}
    if gld:
        f[90] = 'Cairo'
        f[91] = 'C'
        f[103] = 1
    return encrypt_aes_cbc(ProtoCodec.enc(f), Key, Iv)


def parse_major_login_response(raw):
    for off in range(0, min(200, max(0, len(raw) - 32))):
        f = ProtoCodec.dec(raw[off:])
        if 8 in f:
            v = f[8][0]
            if isinstance(v, (bytes, bytearray)) and len(v) > 100 and (bytes(v[:3]) == b'eyJ'):
                return f
    return None


def parse_login_data_response(raw, k, iv):
    for off in range(0, min(64, len(raw) - 16)):
        d = decrypt_aes_cbc(raw[off:], k, iv)
        if d:
            f = ProtoCodec.dec(d)
            if f and (14 in f or 32 in f or 4 in f):
                return f
    for off in range(0, min(64, len(raw) - 16)):
        f = ProtoCodec.dec(raw[off:])
        if f and (14 in f or 32 in f or 4 in f):
            return f
    return None


def is_emote_equipped(T):
    try:
        host = CLIENT.split('//')[1].split('/')[0]
        Hrr = {'User-Agent': 'UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)',
               'Content-Type': 'application/x-www-form-urlencoded',
               'X-Unity-Version': '2018.4.12f1', 'X-GA-SV': ga_sv(),
               'X-GA': 'v1 1', 'ReleaseVersion': OB,
               'Authorization': 'Bearer ' + T, 'Host': host}
        ReQ = requests.post(f'{CLIENT}/ChooseEmote', headers=Hrr,
                            data=bytes.fromhex('CA F6 83 22 2A 25 C7 BE FE B5 1F 59 54 4D B3 13'),
                            verify=False, timeout=10)
        return ReQ.status_code == 200
    except Exception:
        return False


def parse_squad_response(hex_data):
    try:
        raw = bytes.fromhex(hex_data)
        outer = ProtoCodec.dec(raw)
        if 5 not in outer or not outer[5]:
            return None
        inner = ProtoCodec.dec(outer[5][0])
        team_id = None
        if 1 in inner and inner[1]:
            v = inner[1][0]
            if isinstance(v, int):
                team_id = v
            elif isinstance(v, (bytes, bytearray)):
                team_id = int.from_bytes(v, 'big')
        sq_chat = '1'
        if 14 in inner and inner[14] and (17 in inner) and inner[17]:
            v = inner[17][0]
            sq_chat = v.decode('utf-8', errors='ignore') if isinstance(v, (bytes, bytearray)) else str(v)
        sq_ghost = '1'
        if 31 in inner and inner[31]:
            v = inner[31][0]
            sq_ghost = v.decode('utf-8', errors='ignore') if isinstance(v, (bytes, bytearray)) else str(v)
        else:
            sq_ghost = sq_chat
        if team_id:
            return {'team_id': team_id, 'sq': sq_chat, 'sq_ghost': sq_ghost}
        return None
    except:
        return None