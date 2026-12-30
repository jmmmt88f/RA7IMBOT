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

__all__ = ['ProtoCodec', 'encrypt_aes_cbc', 'decrypt_aes_cbc', 'encode_uid_hex',
           'encode_varint', 'pack_varint_field', 'pack_length_field',
           'build_protobuf', 'build_packet']


class ProtoCodec:

    @staticmethod
    def vi(n):
        o = []
        while True:
            b = n & 127
            n >>= 7
            if n:
                b |= 128
            o.append(b)
            if not n:
                return bytes(o)

    @staticmethod
    def enc(f):
        b = bytearray()
        for k, v in f.items():
            if isinstance(v, bool):
                b += ProtoCodec.vi(k << 3 | 0) + ProtoCodec.vi(int(v))
            elif isinstance(v, int):
                b += ProtoCodec.vi(k << 3 | 0) + ProtoCodec.vi(v)
            elif isinstance(v, dict):
                d = ProtoCodec.enc(v)
                b += ProtoCodec.vi(k << 3 | 2) + ProtoCodec.vi(len(d)) + d
            else:
                d = v.encode() if isinstance(v, str) else bytes(v)
                b += ProtoCodec.vi(k << 3 | 2) + ProtoCodec.vi(len(d)) + d
        return bytes(b)

    @staticmethod
    def dec(bl):
        f = {}
        i = 0
        n = len(bl)
        while i < n:
            try:
                k, i = ProtoCodec.rv(bl, i)
            except:
                break
            if k == 0:
                i += 1
                continue
            fn, wt = (k >> 3, k & 7)
            try:
                if wt == 0:
                    v, i = ProtoCodec.rv(bl, i)
                elif wt == 2:
                    ln, i = ProtoCodec.rv(bl, i)
                    if ln < 0 or i + ln > n:
                        break
                    v = bl[i:i + ln]
                    i += ln
                elif wt == 5:
                    if i + 4 > n:
                        break
                    v = bl[i:i + 4]
                    i += 4
                elif wt == 1:
                    if i + 8 > n:
                        break
                    v = bl[i:i + 8]
                    i += 8
                else:
                    i += 1
                    continue
            except:
                i += 1
                continue
            f.setdefault(fn, []).append(v)
        return f

    @staticmethod
    def rv(bl, i):
        r = s = 0
        while i < len(bl):
            b = bl[i]
            i += 1
            r |= (b & 127) << s
            if not b & 128:
                return (r, i)
            s += 7
        return (r, i)


def encrypt_aes_cbc(d, k, iv):
    return AES.new(k, AES.MODE_CBC, iv).encrypt(pad(d, 16))


def decrypt_aes_cbc(d, k, iv):
    try:
        return unpad(AES.new(k, AES.MODE_CBC, iv).decrypt(d), 16)
    except:
        return None


def encode_uid_hex(H, Tp):
    e, H = ([], int(H))
    while H:
        e.append(H & 127 | (128 if H > 127 else 0))
        H >>= 7
    return bytes(e).hex() if Tp == 'Uid' else None


def encode_varint(N):
    H = []
    while True:
        b = N & 127
        N >>= 7
        if N:
            b |= 128
        H.append(b)
        if not N:
            return bytes(H)


def pack_varint_field(fn, v):
    return encode_varint(fn << 3 | 0) + encode_varint(v)


def pack_length_field(fn, v):
    d = v.encode() if isinstance(v, str) else bytes(v)
    return encode_varint(fn << 3 | 2) + encode_varint(len(d)) + d


def build_protobuf(f):
    p = bytearray()
    for k, v in f.items():
        if isinstance(v, dict):
            p.extend(pack_length_field(k, bytes(build_protobuf(v))))
        elif isinstance(v, bool):
            p.extend(pack_varint_field(k, int(v)))
        elif isinstance(v, int):
            p.extend(pack_varint_field(k, v))
        elif isinstance(v, (str, bytes)):
            p.extend(pack_length_field(k, v))
    return p


def build_packet(Pk, N, K, V):
    PkEnc = encrypt_aes_cbc(bytes.fromhex(Pk), K, V).hex()
    L = hex(len(PkEnc) // 2)[2:]
    L = '0' + L if len(L) == 1 else L
    H = N + {2: '000000', 3: '00000', 4: '0000', 5: '000'}.get(len(L), '0000')
    return bytes.fromhex(H + L + PkEnc)