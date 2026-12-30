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

__all__ = ['LOGIN', 'CLIENT', 'OB', 'PAYLOAD_OB', 'VER', 'REGION',
           'FIELD_57', 'FIELD_74', 'FIELD_77', 'FIELD_94', 'FIELD_102_HEX',
           'FIELD_106', 'FIELD_107', 'FIELD_108_HEX', 'ga_sv', 'Key', 'Iv',
           'API_HOST', 'API_PORT', 'console', 'lock', 'app', 'bot_queue',
           'bots_registry', 'COLORS', 'BANNERS', 'random_color', 'random_banner',
           'SPAM_WORKERS', 'SPAM_CYCLE_DELAY', 'SPAM_MAX_CYCLES',
           'SPAM_SIZE_MIN', 'SPAM_SIZE_MAX', 'SPAM_BOT_TIMEOUT', 'SPAM_HOLD_AFTER',
           'SPAM_SQUAD_HOLD']

LOGIN, CLIENT = ('https://loginbp.ppmainecoonghj.com', 'https://clientbp.ppmainecoonghj.com')

OB, PAYLOAD_OB, VER, REGION = ('OB56', 'OB56', '1.135.3', 'ME')

FIELD_57 = '7428b253defc164018c604a1ebbfebdf'
FIELD_74 = '/data/app/com.dts.freefireth-IvlePL3CBy1rVOMJGfd-wA==/lib/arm64'
FIELD_77 = '2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-IvlePL3CBy1rVOMJGfd-wA==/base.apk'
FIELD_94 = 'KqsHT60SZJ2vbUIUIKXlL1vAhOPCowY+c96F3FQ1xVV6FLAULrqvG8rcurMU2tygUYH9ae+rcUYyH9rNoJ/pdHo7KP0='
FIELD_102_HEX = '42501612005d5e004a570f445e07160e4a6e0f020f5d0f7d5c0f7c0b535d6d0f0262'
FIELD_106 = 'https://dl.ak.freefiremobile.com/live/ABHotUpdates/|https://core-ak.freefiremobile.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685'
FIELD_107 = '1.108e74e66cea27d2'
FIELD_108_HEX = '47475245010101007a020000cff8833a5bee5906e5491c638e6fa114a744e3e5e131eac82310a768847fb8358a817489c1945625a1344568c754ead36f88f25313b5749eecaaaa3a81f91d6bf2efab57aec61f459261933d46ac0835f156906845d2bf0a36bc2dcbfaecd52f398451f027a960103c56929296c279bb428a2fb877d51a453853da6dae08a5cf7177ff990b78adcf8e13e4ec37ba9d6573f3fcbb33f24c455cdf062fec3ff9c2f920dbec40bd27f1703dbf258c6a335cfcc6a1da0ea6d8f1398c3c30cb71664fda515b81ea574bd5e9d17e0f4893a1fcbc9ad0397476ae29c6181d6bdaaef5139dda6120f23ba15654edbbf9b656ad8892debe8e2ca14be60c59ef8e02af8521c3fc7b6ca72be69a0124992a6149ce372031053a0de911d0b69fdab5eb3111e7bca4214ec70c770dce025496730de0e0674e3a9574872596193b399aa4ac78a77ba91499bb9eddd50d5bb76b74ed9bb34ffddfad145caa8c627e09b1b9845c71a38bc4b8551d706a8bcb7906a1db46a8e28b93110e64aafe19c65fca22871b347a1bb1274ef34aa3dca5a13538039969970023565968470f021627f84062e8d6a86a527fd61e8bf0e5fe6a76a06bf338f4369ab0ebe1f1968d814ced7504ccc7fe6af86bb1eb3a2e243ededc38d72b41b414c398500d3132147b991c589cd1096b1d3d777c2cfae8076f044e1812cdfc645af4eeacaa57ebc8636ae5390c52b7206754ed5674b94cdf124878f56682cfc10b4c9c2695a74afb63a47b106ad76688cf936554d9dca3bcf20da3c5f52842dc7449c32c4323bb748753eb5839303c482e3b25471ab4f75c507354a478f1f0c6cab601d4e63653c5bc756dd5cd687d47b0825bda0b728faef36a9db60cd2e8e2dfe001a94fc5f7773117c13ca7d97ea3578ef3933ce6db8f5394665aebebd4ea34b7e009744519255da18e0e8c11cd3e54'


def ga_sv():
    return str(int(time.time()))


Key = bytes([52, 62, 33, 63, 68, 77, 70, 42, 52, 85, 43, 58, 84, 36, 46, 52])
Iv = bytes([116, 114, 117, 49, 42, 101, 78, 33, 116, 73, 67, 46, 98, 125, 106, 126])

API_HOST, API_PORT = ('0.0.0.0', 26365)

console, lock, app = (Console(), threading.Lock(), Flask(__name__))

bot_queue, bots_registry = (Queue(), [])

COLORS = ['FF6B6B', '4ECDC4', '45B7D1', '96CEB4', 'FFD93D', 'FF8C42', 'D9676B',
          '6C5B7B', 'A8E6CF', 'D4A5A5', 'FFB347', '5F9EA0', 'E6B800', '66CC66',
          '6699CC', 'FF9966', 'CC99CC', '99CC99', 'FFCC99', '99CCFF', 'FF9999',
          '99FF99', 'FFCC66', '66CCCC', 'CCCC66', '9966CC', 'FF6666', '33CC99',
          '3399CC', '993366', '669966', 'CC6633', '6666CC', 'FF6633']

BANNERS = [902000306, 902000305, 902000017, 902000011, 902000091, 902000207,
           902050001, 902050002, 902050003, 902050004, 902050005, 902050006]


def random_color():
    return random.choice(COLORS)


def random_banner():
    return random.choice(BANNERS)


# ================= FAST SPAM CONFIG =================
SPAM_WORKERS       = int(os.environ.get("SPAM_WORKERS", "5"))
SPAM_CYCLE_DELAY   = float(os.environ.get("SPAM_CYCLE_DELAY", "0.0"))
SPAM_MAX_CYCLES    = int(os.environ.get("SPAM_MAX_CYCLES", "0"))
SPAM_SIZE_MIN      = 2
SPAM_SIZE_MAX      = 6
SPAM_BOT_TIMEOUT   = float(os.environ.get("SPAM_BOT_TIMEOUT", "8.0"))
SPAM_HOLD_AFTER    = float(os.environ.get("SPAM_HOLD_AFTER", "0.8"))
SPAM_SQUAD_HOLD    = float(os.environ.get("SPAM_SQUAD_HOLD", "1.5"))