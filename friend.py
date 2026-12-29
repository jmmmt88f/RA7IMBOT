# -*- coding: utf-8 -*-
"""RA7 friend-request API helper.

Uses the request payload format from the supplied working friend-request source,
while keeping the website's existing send_friend_request(login, target_uid) interface.
"""
import os

import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

# Same API key/IV used by the supplied friend-request implementation.
_FRIEND_API_KEY = bytes([52, 62, 33, 63, 68, 77, 70, 42, 52, 85, 43, 58, 84, 36, 46, 52])
_FRIEND_API_IV = bytes([116, 114, 117, 49, 42, 101, 78, 33, 116, 73, 67, 46, 98, 125, 106, 126])
_DEFAULT_CLIENT_HOST = "https://clientbp.ppmainecoonghj.com"


def _varint(value: int) -> bytes:
    value = int(value)
    if value < 0:
        raise ValueError("UID must be positive")
    out = bytearray()
    while value > 0x7F:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _encrypt_uid(uid: int) -> bytes:
    uid = int(uid)
    if uid <= 0:
        raise ValueError("UID must be a positive number")
    return _varint(uid)


def build_body(target_uid: int) -> bytes:
    # Protobuf: field 1 fixed account marker, field 2 target UID, field 3 = true.
    raw = bytes.fromhex("08a7c4839f1e10") + _encrypt_uid(target_uid) + b"\x18\x01"
    return AES.new(_FRIEND_API_KEY, AES.MODE_CBC, _FRIEND_API_IV).encrypt(
        pad(raw, AES.block_size)
    )


async def remove_friend(login: dict, bot_uid, target_uid, timeout: float = 15.0):
    """Returns (ok, code)."""
    try:
        token = str(login.get("token") or "").strip()
        if not token:
            return False, "auth"
        raw = b"\x08" + _encrypt_uid(bot_uid) + b"\x10" + _encrypt_uid(target_uid)
        body = AES.new(_FRIEND_API_KEY, AES.MODE_CBC, _FRIEND_API_IV).encrypt(pad(raw, AES.block_size))
        base = str(login.get("server_url") or _DEFAULT_CLIENT_HOST).rstrip("/")
        headers = {"Authorization": f"Bearer {token}", "X-Unity-Version": "2018.4.11f1", "X-GA": "v1 1",
                   "ReleaseVersion": str(login.get("release_version") or os.environ.get("FF_RELEASE") or "OB56"),
                   "Content-Type": "application/x-www-form-urlencoded",
                   "User-Agent": "Dalvik/2.1.0 (Linux; Android 9)"}
        async with httpx.AsyncClient(verify=False, timeout=timeout) as client:
            r = await client.post(base + "/RemoveFriend", headers=headers, content=body)
        return (True, "removed") if r.status_code == 200 else (False, f"http_{r.status_code}")
    except Exception:
        return False, "error"


async def send_friend_request(login: dict, target_uid, timeout: float = 15.0):
    """Returns (ok, code): sent | region | auth | http_<status> | error."""
    try:
        uid = int(str(target_uid).strip())
        if uid <= 0:
            return False, "invalid_uid"
        token = str(login.get("token") or "").strip()
        if not token:
            return False, "auth"

        base = str(login.get("server_url") or _DEFAULT_CLIENT_HOST).rstrip("/")
        if not base.startswith(("http://", "https://")):
            return False, "error"

        release = str(
            login.get("release_version")
            or os.environ.get("FF_RELEASE")
            or "OB56"
        )
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Unity-Version": "2018.4.11f1",
            "X-GA": "v1 1",
            "ReleaseVersion": release,
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Dalvik/2.1.0 (Linux; Android 9)",
            "Accept-Encoding": "gzip",
            "Connection": "Keep-Alive",
        }
        async with httpx.AsyncClient(verify=False, timeout=timeout) as client:
            response = await client.post(
                base + "/RequestAddingFriend",
                headers=headers,
                content=build_body(uid),
            )

        if response.status_code == 200:
            return True, "sent"
        body_text = (response.text or "")[:300]
        if "NOT_SAME_REGION" in body_text:
            return False, "region"
        if response.status_code in (401, 403):
            return False, "auth"
        return False, f"http_{response.status_code}"
    except ValueError:
        return False, "invalid_uid"
    except Exception:
        return False, "error"
