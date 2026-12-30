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

__all__ = ['garena_oauth', 'http_post', 'call_major_login', 'ping_login', 'get_login_data']


def garena_oauth(uid, pw):
    try:
        r = requests.post(
            'https://100067.connect.garena.com/oauth/guest/token/grant',
            headers={
                'User-Agent': 'GarenaMSDK/4.0.42(Redmi 2404ARN45A ;Android 13;en;IN;app 2.132.0 2019118721;)',
                'Accept': 'application/json',
                'Accept-Encoding': 'gzip',
                'Connection': 'Keep-Alive'
            },
            data={
                'uid': uid, 'password': pw, 'response_type': 'token',
                'client_type': '2',
                'client_secret': '2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3',
                'client_id': '100067'
            },
            timeout=20, verify=False
        )
        if r.status_code in (400, 401, 403):
            body = (r.text or '')[:200]
            return None, f'بيانات خاطئة (HTTP {r.status_code}): {body}', 'auth'
        if r.status_code != 200:
            return None, f'HTTP {r.status_code}', 'network'
        try:
            j = r.json()
        except Exception:
            return None, f'رد غير JSON: {(r.text or "")[:150]}', 'network'
        d = j.get('data', j)
        if not d.get('access_token') or not d.get('open_id'):
            err = j.get('error_description') or j.get('error') or str(j)[:200]
            return None, f'OAuth فشل: {err}', 'auth'
        return d, None, None
    except requests.exceptions.Timeout:
        return None, 'OAuth timeout (شبكة بطيئة)', 'network'
    except requests.exceptions.ConnectionError as e:
        return None, f'OAuth فشل اتصال: {e}', 'network'
    except Exception as e:
        return None, f'OAuth استثناء: {e}', 'network'


def http_post(url, data, headers, timeout=15):
    try:
        r = requests.post(url, data=data, headers=headers, timeout=timeout, verify=False)
        return r.content if r.status_code == 200 else None
    except:
        return None


def call_major_login(p, rv, srv):
    return http_post(
        f'{srv}MajorLogin', p,
        {
            'User-Agent': 'UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)',
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Unity-Version': '2018.4.12f1',
            'X-GA-SV': ga_sv(),
            'X-GA': 'v1 1',
            'ReleaseVersion': rv
        }
    )


def ping_login():
    return http_post(
        LOGIN + '/Ping', encrypt_aes_cbc(b'', Key, Iv),
        {
            'User-Agent': 'UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)',
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Unity-Version': '2018.4.12f1',
            'X-GA-SV': ga_sv(),
            'X-GA': 'v1 1',
            'ReleaseVersion': OB,
            'Accept': '*/*',
            'Accept-Encoding': 'deflate, gzip',
            'Authorization': 'Bearer',
            'Host': 'loginbp.ppmainecoonghj.com'
        }
    )


def get_login_data(p, t, base):
    host = base.split('//')[1].split('/')[0]
    return http_post(
        f'{base.rstrip("/")}/GetLoginData', p,
        {
            'User-Agent': 'UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)',
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Unity-Version': '2018.4.12f1',
            'X-GA-SV': ga_sv(),
            'X-GA': 'v1 1',
            'ReleaseVersion': OB,
            'Authorization': f'Bearer {t}',
            'Host': host
        }
    )