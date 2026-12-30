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

__all__ = ['_JOIN_DATA', '_JOIN_S', '_JOIN_11', 'join_squad_packet',
           'exit_room_packet', 'emote_packet', 'open_squad_packet',
           'change_squad_packet', 'send_invite_packet', 'open_chat_packet',
           'message_packet', 'ghost_packet', 'calc_init_watermark', 'init_cmd',
           'build_auth', 'build_chat_token', 'post_auth_packet', 'post_auth_sequence']

_JOIN_DATA = '088B823A900F2FEF020101000000000A0013000100080002F53C79700F000000467625141100000165a0d8d0ca3ca4f96a478e430000004f00000100cacfa16d'

_JOIN_S = 'tY_S\x13\x08\x01MQ\x05\x03\x08\x05\x03RX\x08R\x06\x02S\x05RP\x00\x08\x00\x05\x01\x07\n\x00QP\x05\x08\t\x01\x0f\x01\x11\x01\x02JuTAEN\x1e\x02\x1c\x02\x1f\x13\x08\x03M\x1cDbz_Q@}p_QOgsC\x1dYVI\x04UAAj_ga\x04\x12\x00K\x1d\x07_t\x19b\x08Cx\x02UeGat\x1fTTCBLER\x06\x01\r\x0c\x12\x06\x05NxfQH~CrF\x0fBdPGYarQ~aDI_Tt\x05h\n\x15\nL\\Nh\x00~G\x0et\x00eb]VQ\x06t^F[ZIGxCdZD\x0b\x11\x02Onc}eCF\x19_JW\x0faU\x03pp\x00FZf\x02\x05CApD\x7f\x0f\x13\nJ\x03\x0e\t\x00\x00T\x06\x03DwB\x0fp\t{\x0f|UF^XzepVzA\r\x10\x07\x08Ey\x1a|nxg\x00DekW\x02eD\x03vCw\x7fT\x02\\E\x03\x04zz\x0b\x13\nMr\x18zTzK}\x7fqE]vnvwROuheYvwduvQ\r\x1a\x05M\x06z\x1dfXfzvHFc~dXUz}O\x1aB\x05t\x02i\x1co_\x04\x12\x03\x07J\x06b\x03\x0eqlfvbEstgu~wB\x01v@`yI\x02ZPx\x0c\x14\x03NR\x02yBZvuD_cd\x04q]lH]\x07bD}pCe\t\x04t\n'

_JOIN_11 = '\x03bbSQ60VfcVdcAdV2KyoVlXldIqkFbt7UeoZLc5GGPZVwVdQA55QxQylclAjnmQWmvEo/lYSmNehvt0c3aVaQQajSPDSnrI2wYQVjGeqgEs4wegZVft9OIPvzBI/VhJa2vi25uFnMeEc9cGXNfIPlr7Q0c9GaIQ2kHX13T7KYd8qj2GeUnYcJtC15Rg9SOo8MMb3flfcS4Dl56r2eC4Bpe5cubXBFRPVTn/VcWLd9TKFe6gOrOs6wHF20yXB+4JxYhX8KPIHA7ZGmFl23xYebI59megwtWqTdSpH5xUF6lniSU4fnzw9CGrxr2P5eR4OxQOzK0njwGv6gzxHxldoSZwaKDGdRFGCyGRucPAHa4tyP9ixvU/IUQ48lSSVw0B06fkg2I29p+w75UOWEO04NY5JXEM/XSf5MHDjh6mItKRtL8V9HD/fDWGTDhk4NaZbtJBXg9xaNKpczP3QU09ubT60uNnKlJASTg15CF8NmKeJPI3Jxc1wMf7C9LTGsgaJtuq9yvE57SkfOL9ovlv4JFPARmYdS6uqfk7blC7ngCGXY/0meOvzSOQ=='


def join_squad_packet(code, K, V):
    return build_packet(build_protobuf({1: 4, 2: {4: "\x01\x07\t\n\x0b\x12\x19 '", 5: str(code), 6: 6, 8: 1, 9: {1: _JOIN_DATA, 2: 77, 3: _JOIN_S, 4: 'w^_R', 6: 11, 7: '\x14va\x04\x00\x02\x15\x13', 8: VER, 9: 3, 10: 2, 11: _JOIN_11}, 11: {1: 'IDC4', 2: 209, 3: 'ME'}, 13: 'pt-br', 16: '7OR\x19', 20: '\x08\x15', 27: '\x08H\x10\x03'}}).hex(), '0515', K, V)


def exit_room_packet(idT, K, V):
    return build_packet(build_protobuf({1: 7, 2: {1: idT}}).hex(), '0515', K, V)


def emote_packet(target_id, emote_id, K, V):
    return build_packet(build_protobuf({1: 21, 2: {1: 804266880, 2: 909000001, 5: {1: int(target_id), 3: int(emote_id)}}}).hex(), '0515', K, V)


def open_squad_packet(K, V, region):
    # long opaque payload for open-squad request
    _sq_payload = (
        '745d59541601024c01015f02020d0905030304570608570d57060d53540402025f5707545301060613050645775945454c18021c051e1a030649'
        '1a4760785c53477d735a53486073421b5d5841075642426f5c63610914084e1f005e721f6001467e0c51634263771f5f5546424345566601'
        '04040f13050445636e74634379505365047256665e405459657766510f615a5250420d11084858416a0d7a470c720065655c5f5a037058'
        '4559584a457f43675f460c16024e477a4258430c6050417a45545c47786456597a7a7163545907714109160849667377607d0b4a07657c'
        '5c45045f5d784f5b5665096464065875620411050d4d7f7444766661406a6205545d5b5f74507e0b0b535c67580877607d0a1a0148761e'
        '795678487f7871465874697177534971666d5a7574677075550d17034503781a675e60787f4d406d7a625d57797d441b47057b026d1a68'
        '5a0d1102044b0d60040d706067756547767d66777b7f46007346667e43065e5c780813074c5606764057727546596364037054674d5901'
        '61467f73416209077108'
    )
    _sq_token = (
        '0362625351363559382b505637416456324b796f566c6364724541566d46795954394b384445494d7a4b646d4b4231562f2b5a72757775'
        '4a307847426c36712b38683863796b56447967524f4e3676493259347a646974684371364b73464d33724e534a4c4274594f3256565a54'
        '65786235484c324c39544a7652514c55374a525663696154544d46776e594e4b4c35353150336c5831475150635668615a77396251674b'
        '4d30395a4b6a2f4d675a38656d66757a6e4b356f5a6734367841626a7761363273366235636469637867386a6d4e4944594c383638686e'
        '756c3044316a4e445636444a4a69614758456154782b5450696c6f69476f58333638497234563266697a63783934436f55627350397658'
        '55683438356a626233356a717a5577504365554c55776374534574456d68426c3957453943524873422b76504a39704863323479517a70'
        '446c74644779536f6a6a4f573166433343413733374e617255546d734a70355431686b35635853307134557a6f7a6b75684b6d42423067'
        '354f4563634b627a68506c585943712f666a59767531624174504d766437486f4e6e39696e53767679796c6156386e315837636b797838'
        '4575626b5868414734565069425961556a75667a2b75675a474164356872324c3156615434613143485745702f6b446142364849434b75'
        '6f705770706c703151373265463252744f62544957487775305a6753474659514266396f6e48744e7a5035336e72457072366f6c53494553'
        '54393839414f494858313471384d4a5763546d514267486d6c3456454c617354426d6f2b36764149525752783664617256692f34514756'
        '6f4c785944593359477a366e513d3d'
    )
    fields = {
        1: 1,
        2: {
            2: '\x01',
            3: 1,
            4: 3,
            5: 'ar',
            8: {1: 'IDC4', 2: 145, 3: 'ME'},
            9: 1,
            10: '01030407090a0b12191a201d2729',
            11: 1,
            13: 1,
            14: {
                1: {6: 56},
                2: 731,
                3: _sq_payload,
                4: 'w]ZP',
                6: 11,
                7: '140b7d71715b751011',
                8: VER,
                9: 3,
                10: 2,
                11: _sq_token,
            },
            19: 329,
            21: '374f5219',
            24: {1: 21},
        },
    }
    if region.lower() == 'ind':
        packet = '0514'
    elif region.lower() == 'bd':
        packet = '0519'
    else:
        packet = '0515'
    return build_packet(build_protobuf(fields).hex(), packet, K, V)


def change_squad_packet(size, target_uid, K, V, region):
    fields = {1: 17, 2: {1: int(target_uid), 2: 1, 3: int(size - 1), 4: 62, 5: '\x1a', 8: 5, 13: 329}}
    if region.lower() == 'ind':
        packet = '0514'
    elif region.lower() == 'bd':
        packet = '0519'
    else:
        packet = '0515'
    return build_packet(build_protobuf(fields).hex(), packet, K, V)


def send_invite_packet(size, target_uid, K, V, region):
    fields = {1: 2, 2: {1: int(target_uid), 2: region, 4: int(size)}}
    if region.lower() == 'ind':
        packet = '0514'
    elif region.lower() == 'bd':
        packet = '0519'
    else:
        packet = '0515'
    return build_packet(build_protobuf(fields).hex(), packet, K, V)


def open_chat_packet(team_id, sq, K, V):
    fields = {1: 3, 2: {1: team_id, 3: 'en', 4: str(sq)}}
    return build_packet(build_protobuf(fields).hex(), '1215', K, V)


def message_packet(msg, channel_id, K, V):
    fields = {1: channel_id, 2: channel_id, 4: msg, 5: int(time.time()), 7: 2,
              8: 904990072, 9: {1: 'D5M-BOT', 2: random_banner(), 4: 330,
              5: 827001005, 8: 'D5M-BOT', 10: 1, 11: 1, 13: {1: 2},
              14: {1: 1158053040, 2: 8, 3: '\x10\x15\x08\n\x0b\x15\x0c\x0f\x11\x04\x07\x02\x03\r\x0e\x12\x01\x05\x06'}},
              10: 'en', 13: {2: 2, 3: 1}}
    inner_hex = build_protobuf(fields).hex()
    full_hex = '080112' + encode_varint(len(inner_hex) // 2).hex() + inner_hex
    return build_packet(full_hex, '1215', K, V)


def ghost_packet(team_id, name, sq, K, V):
    fields = {1: 61, 2: {1: int(team_id), 2: {1: int(team_id), 2: 1159,
              3: f'[b][c][{random_color()}]{name}', 5: 12, 6: 999, 7: 1,
              8: {2: 1, 3: 1}, 9: 3}, 3: str(sq)}}
    return build_packet(build_protobuf(fields).hex(), '0515', K, V)


def calc_init_watermark(server_addr, server_port, key):
    import zlib, ipaddress
    try:
        buf = ipaddress.IPv4Address(str(server_addr)).packed + int(server_port).to_bytes(2, 'big')
    except Exception:
        return 0
    if key:
        buf += key.encode() if isinstance(key, str) else bytes(key)
    return zlib.crc32(buf) & 4294967295


def init_cmd():
    import random as _r
    return _r.randint(101, 149)


def build_auth(aid, tok, ts, k, iv, reg='ME', watermark=0):
    uh = f'{int(aid):016x}'
    th = f'{int(ts):08x}'
    e = encrypt_aes_cbc(tok.encode(), k, iv).hex()
    ln = f'{len(e) // 2:08x}'
    ts2 = int(time.time())
    return f'{init_cmd():02x}15{uh}{th}00000000{ts2:08x}{ln}{e}'


def build_chat_token(aid, jwt, ts, k, iv):
    uh = f'{int(aid):016x}'
    th = f'{int(ts):08x}'
    e = encrypt_aes_cbc(jwt.encode(), k, iv).hex()
    ln = f'{len(e) // 2:08x}'
    return f'{init_cmd():02x}15{uh}{th}{ln}{e}'


def post_auth_packet(prefix, fields, key, iv):
    body = encrypt_aes_cbc(ProtoCodec.enc(fields), key, iv)
    return bytes.fromhex(prefix) + len(body).to_bytes(4, 'big') + body


def post_auth_sequence(key, iv):
    return [('online', post_auth_packet('1d15', {1: 6, 2: {1: 3, 2: '2019121489', 3: 2, 4: 1}}, key, iv)),
            ('chat', post_auth_packet('1215', {1: 3, 2: {2: 5, 3: 'en'}}, key, iv)),
            ('online', post_auth_packet('0e15', {1: 32}, key, iv))]