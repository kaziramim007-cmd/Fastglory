# -*- coding: utf-8 -*-
"""
DEV ABIR GLORY — Fast & Stable Guest Account Generator, Bio Updater & Clan Join Helper
- Direct-IP Smart Concurrency & 429 Circuit Breaker (prevents 15-20 min hangs & IP burnout)
- Strict socket timeouts & clean session lifecycle (safe for multi-day uptime)
- Automatic clan join retries & thread-safe file/cache locking
- Optional rotating HTTP/HTTPS proxies (PROXY_URLS / GEN_PROXY_LIST env or data/proxies.txt)
"""

import hmac
import hashlib
import re
import requests
from requests.adapters import HTTPAdapter
import string
import random
import secrets
import json
import time
import os
import uuid
import threading
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Optional, List, Any, Tuple

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import urllib3
import socket

try:
    import db
except Exception:
    db = None

try:
    import reqClan_pb2
except Exception:
    reqClan_pb2 = None

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
try:
    import urllib3.util.connection as _u3_conn
    _u3_conn.allowed_gai_family = lambda: socket.AF_INET
except Exception:
    pass

# ==================== CONFIG ====================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.abspath(
    os.environ.get("ABIR_DATA_DIR")
    or os.environ.get("DATA_DIR")
    or os.path.join(CURRENT_DIR, "data")
)
os.makedirs(DATA_DIR, exist_ok=True)
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
DEVICES_FILE = os.path.join(DATA_DIR, "devices.json")
PROXIES_FILE = os.path.join(DATA_DIR, "proxies.txt")

try:
    GEN_MAX_WORKERS = max(4, min(24, int(os.environ.get("GEN_MAX_WORKERS", "16") or "16")))
except (TypeError, ValueError):
    GEN_MAX_WORKERS = 16

REGISTER_DELAY_SEC = 0.0

_RAW_PROXY_ENV = str(
    os.environ.get("PROXY_URLS")
    or os.environ.get("PROXY_URL")
    or os.environ.get("GEN_PROXY_LIST")
    or ""
).strip()


class Config:
    ACCOUNTS_FILE = ACCOUNTS_FILE
    API_HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    API_SECRET_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"

    AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
    AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])

    CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    APP_ID = 100067
    RELEASE_VER = "OB55"
    GAME_VERSION = "1.134.21"
    GAME_VERSION_CODE = "2019121229"
    GA_SV = "1794926872"
    UNITY_VERSION = "2018.4.12f1"

    URL_GUEST_REGISTER = "https://100067.connect.garena.com/api/v2/oauth/guest:register"
    URL_TOKEN_GRANT = "https://100067.connect.garena.com/api/v2/oauth/guest/token:grant"
    URL_MAJOR_LOGIN = "https://loginbp.ppmainecoonghj.com/MajorLogin"
    URL_MAJOR_REGISTER = "https://loginbp.ppmainecoonghj.com/MajorRegister"
    URL_NEWBIE_CHOICE = "https://loginbp.ppmainecoonghj.com/ChooseNewbieChoice"
    URL_GETLOGIN_IND = "https://clientbp.freefireind.in/GetLoginData"

    REGION_LANG = {
        "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
        "ME": "ar", "CIS": "ru", "TH": "th", "EU": "en", "US": "en",
        "SAC": "es", "LK": "en", "VN": "vi", "BR": "pt", "NA": "en"
    }

    BRAND = "Developer Abir"
    PASSWORD_PREFIX = "TANVIR"
    NICK_PREFIX = "Ƭᴀɴᴠɪʀ×͜×"


REGIONAL_IPS = {
    "BD": ["103.145.210.140", "103.191.178.178", "103.191.179.228", "103.205.180.12", "103.108.144.50"],
    "IND": ["103.212.144.10", "49.36.128.45", "106.51.72.18", "117.211.89.20"],
    "ME": ["178.130.120.15", "82.167.12.33", "212.100.220.14"],
    "SG": ["103.252.112.5", "118.189.15.22", "165.225.112.44"],
    "ID": ["103.10.66.12", "180.252.88.19", "114.124.200.55"],
    "PK": ["110.37.224.15", "182.185.120.25"],
    "VN": ["14.161.20.15", "113.160.224.10", "171.244.10.18"],
    "TH": ["1.46.128.10", "49.228.100.12", "171.96.200.14"],
    "BR": ["177.71.128.15", "187.45.192.20", "200.160.2.10"],
    "NA": ["104.244.42.10", "172.56.21.14", "198.51.100.22"],
    "US": ["104.244.42.10", "172.56.21.14", "198.51.100.22"],
    "SAC": ["181.48.10.12", "190.210.44.15"],
    "EU": ["185.60.112.15", "195.12.230.20"],
}

REGIONAL_AREAS = {
    "BD": [("Dhaka", "A"), ("Chittagong", "B"), ("Rajshahi", "C"), ("Sylhet", "E"), ("Khulna", "D")],
    "IND": [("Mumbai", "A"), ("Delhi", "B"), ("Bangalore", "C"), ("Kolkata", "D")],
    "ME": [("Riyadh", "A"), ("Dubai", "B"), ("Jeddah", "C"), ("Cairo", "D")],
    "SG": [("Singapore", "A")],
    "ID": [("Jakarta", "A"), ("Surabaya", "B"), ("Bandung", "C")],
    "PK": [("Karachi", "A"), ("Lahore", "B"), ("Islamabad", "C")],
    "VN": [("Hanoi", "A"), ("Ho Chi Minh", "B")],
    "TH": [("Bangkok", "A"), ("Chiang Mai", "B")],
    "BR": [("Sao Paulo", "A"), ("Rio de Janeiro", "B")],
    "NA": [("New York", "A"), ("Los Angeles", "B")],
    "US": [("New York", "A"), ("Los Angeles", "B")],
    "SAC": [("Bogota", "A"), ("Lima", "B")],
    "EU": [("Frankfurt", "A"), ("London", "B")],
}

DEVICES = [
    ("Asus ASUS_AI2501_B", "Android OS 12 / API-31 (SP1A.210812.016.C2)", "Adreno (TM) 640", "OpenGL ES 3.2"),
    ("Redmi Note 12 Pro", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 618", "OpenGL ES 3.2"),
    ("Samsung SM-M135F", "Android OS 13 / API-33 (TP1A.220624.014)", "Mali-G68", "OpenGL ES 3.2"),
    ("Realme RMX3630", "Android OS 12 / API-31 (SP1A.210812.016)", "Adreno (TM) 610", "OpenGL ES 3.2"),
    ("Vivo V2149", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 642L", "OpenGL ES 3.2"),
    ("OnePlus CPH2411", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 730", "OpenGL ES 3.2"),
    ("Poco M4 Pro 5G", "Android OS 12 / API-31 (SP1A.210812.016)", "Mali-G57 MC2", "OpenGL ES 3.2"),
]

DEVICE_MODELS = [
    ("Redmi Note 12 Pro", "13"),
    ("Samsung SM-M135F", "13"),
    ("Realme RMX3630", "12"),
    ("Vivo V2149", "13"),
    ("OnePlus CPH2411", "13"),
    ("Poco M4 Pro 5G", "12"),
    ("Xiaomi POCO X3", "11"),
]

FIELD_22 = bytes.fromhex(
    "47475245010101006d020000b260ee08e1f86b4c57f9c70f86bba26ed5d1436bcf52e142db3249d905eded757764991ca31a8373cdd26eab"
    "91b80f3f1f6f262f4f10b895d7b6937ddba30a27197453890e9da49373f736c679b8254e2f8e1623e91084a5fdd5374fe478ff99e010834553fddeb"
    "0bec4018d142e49df9bb236675b67e852f92a43586f7a7d4d0d7a197a1d4da32714dab4d069ad53214e2c33b3877420a12459738c4c619cbd815fa8"
    "78bbd104776bb3e1ac7818d5397b04a666ac57f682763ff2df31bc2f846ddc7904f3dce1bda0c4b01f9698e9166f98c84f92640abe3f6317834a42e"
    "5c12573b46842c1a6ea8fe6ca9c006dca48a2087e1f983dfb5692771e4a0b15b337ad669b1d08b40862b176bace5331b49a767375b1a8469012aa70"
    "a67b55fe71b72478201d0b3ac7269c064c960361e92ee7ba8a42cc6b582bf9b965fb388fa9172ad44c4b073ac23c02080a6bcd106b691ffdf4c7cf7"
    "1e42f2063fcf196e9bddc5e85be1fe5048eb1b31b460efbb46d76195eef9904c4cba326f2e17ff51fec17dd965aa06dadd4ab07d6966e4a7c38e8af"
    "d66dfde56c872bb87516a8f7313c797e4d80e5ad4a5f7afad95c1e0449254adae052e71a3fb98399f93ab30848e0d23252dd45e6fd41bc5fa7303df"
    "b846a8fd713a0032a0b0ae96dfba1bbe41d20abd8099e2cb7fccc329d25bd153029139ef05d090a5093ea557693c0a8d491395b8a23ca844b3887dd"
    "5dfc29ac06f4b9be87883a793211b973465e2644c4f5de02b8ab01571401203fc2740423826858cc6da0194c195d27aac4ec4b9d23d506c1501d064"
    "40aca3fc180926d75d4a004d3dff21eb4ea1e8c86e6c9627248eff953e1d192d5c8efc006a7e512388ef2ebdb72ee3ad42d719f28e8f994e12ebf4c"
    "79f2ffe3abd7408ccd2236a7b89b2606247a732c10c4"
)
KEYSTREAM = bytes([
    0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30,
    0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
    0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31,
    0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30
])

_VERSION_CONFIG_CACHE: Dict[str, Tuple[float, Tuple[str, str, str, str, str]]] = {}
_VERSION_CACHE_TTL = 1800.0
_VERCFG_SIGN_CACHE: Dict[str, str] = {}
DEFAULT_VERCFG_SIGN = "1.ca0297f5195a4bdf"
_FILE_LOCK = threading.Lock()
_CACHE_LOCK = threading.Lock()
_VER_FETCH_LOCK = threading.Lock()
_POOL_LOCK = threading.Lock()
_SHARED_GEN_POOL: Optional[ThreadPoolExecutor] = None

# Proxy pool management
_IP_LOCK = threading.Lock()
_PROXY_LIST_CACHE: List[str] = []
_PROXY_RR_IDX: int = 0

# Direct-IP pacing + fast-fail circuit breaker to prevent Garena HTTP 429 & thread-pool lockups
_DIRECT_REG_LOCK = threading.Lock()
_DIRECT_SEM = threading.BoundedSemaphore(2)  # Max 2 concurrent guest:register calls on a single direct IP
_DIRECT_NEXT_AT: float = 0.0
_DIRECT_STRIKES: int = 0
_DIRECT_LAST_429: float = 0.0
_DIRECT_COOLDOWN_UNTIL: float = 0.0


def _acquire_direct_register_slot() -> Tuple[bool, int]:
    """
    Space out direct-IP guest:register calls and respect active 429 cooldown.
    Returns (allowed, wait_remaining_sec). Never blocks threads for minutes.
    """
    global _DIRECT_NEXT_AT, _DIRECT_STRIKES, _DIRECT_COOLDOWN_UNTIL
    while True:
        wait_for = 0.0
        with _DIRECT_REG_LOCK:
            now = time.time()
            if _DIRECT_COOLDOWN_UNTIL > now:
                return False, max(1, int(_DIRECT_COOLDOWN_UNTIL - now))
            if _DIRECT_STRIKES > 0 and (now - _DIRECT_LAST_429) > 90.0:
                _DIRECT_STRIKES = 0
            if now < _DIRECT_NEXT_AT:
                wait_for = _DIRECT_NEXT_AT - now
            else:
                gap = 0.85 if _DIRECT_STRIKES == 0 else min(2.5, 1.0 + 0.4 * _DIRECT_STRIKES)
                _DIRECT_NEXT_AT = now + gap + random.uniform(0.1, 0.35)
                return True, 0
        time.sleep(min(wait_for, 1.5))


def _report_direct_register_429(retry_after_hdr: Optional[str] = None) -> int:
    """Trigger short, capped circuit breaker on 429 so we fail fast instead of stalling 20 mins."""
    global _DIRECT_NEXT_AT, _DIRECT_STRIKES, _DIRECT_LAST_429, _DIRECT_COOLDOWN_UNTIL
    with _DIRECT_REG_LOCK:
        now = time.time()
        _DIRECT_STRIKES = min(4, _DIRECT_STRIKES + 1)
        _DIRECT_LAST_429 = now
        cd = 12 * (2 ** (_DIRECT_STRIKES - 1))  # 12s, 24s, 48s, 60s max
        if retry_after_hdr and str(retry_after_hdr).strip().isdigit():
            cd = max(cd, int(str(retry_after_hdr).strip()))
        cd = min(90, max(10, cd))
        _DIRECT_COOLDOWN_UNTIL = max(_DIRECT_COOLDOWN_UNTIL, now + cd)
        _DIRECT_NEXT_AT = max(_DIRECT_NEXT_AT, _DIRECT_COOLDOWN_UNTIL)
        return int(_DIRECT_COOLDOWN_UNTIL - now)


def _report_direct_register_ok() -> None:
    global _DIRECT_STRIKES, _DIRECT_COOLDOWN_UNTIL
    with _DIRECT_REG_LOCK:
        _DIRECT_COOLDOWN_UNTIL = 0.0
        if _DIRECT_STRIKES > 0:
            _DIRECT_STRIKES = max(0, _DIRECT_STRIKES - 1)


def _normalize_proxy_line(raw: str) -> Optional[str]:
    s = str(raw or "").strip()
    if not s or s.startswith("#"):
        return None
    if "://" in s:
        return s
    parts = s.split(":")
    if len(parts) == 2:
        return f"http://{parts[0]}:{parts[1]}"
    if len(parts) == 4:
        return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"
    return None


def reload_proxies(extra_raw: str = "") -> List[str]:
    global _PROXY_LIST_CACHE
    raw_items: List[str] = []
    src = extra_raw or _RAW_PROXY_ENV
    if src:
        raw_items.extend(re.split(r"[\n,;]+", src))
    if os.path.exists(PROXIES_FILE):
        try:
            with open(PROXIES_FILE, "r", encoding="utf-8") as f:
                raw_items.extend(f.read().splitlines())
        except Exception:
            pass
    cleaned, seen = [], set()
    for item in raw_items:
        p = _normalize_proxy_line(item)
        if p and p not in seen:
            seen.add(p)
            cleaned.append(p)
    with _IP_LOCK:
        _PROXY_LIST_CACHE = cleaned
    return cleaned


def save_proxies_text(raw_text: str) -> List[str]:
    lines = []
    for line in str(raw_text or "").splitlines():
        p = _normalize_proxy_line(line)
        if p:
            lines.append(p)
    with _FILE_LOCK:
        tmp = PROXIES_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
        os.replace(tmp, PROXIES_FILE)
    return reload_proxies()


def get_proxies_text() -> str:
    if os.path.exists(PROXIES_FILE):
        try:
            with open(PROXIES_FILE, "r", encoding="utf-8") as f:
                return f.read()
        except Exception:
            pass
    return "\n".join(_PROXY_LIST_CACHE)


def get_proxy_count() -> int:
    with _IP_LOCK:
        return len(_PROXY_LIST_CACHE)


reload_proxies()


def get_cooldown_remaining() -> int:
    with _DIRECT_REG_LOCK:
        rem = int(_DIRECT_COOLDOWN_UNTIL - time.time())
        return max(0, rem)


def get_cooldown_info() -> Tuple[int, str]:
    rem = get_cooldown_remaining()
    if rem > 0:
        return rem, f"Garena rate-limit cooldown ({rem}s left)"
    return 0, ""


def get_cooldown_status() -> Dict[str, Any]:
    rem = get_cooldown_remaining()
    return {
        "cooling_down": rem > 0,
        "remaining": rem,
        "strikes": _DIRECT_STRIKES,
        "proxies": get_proxy_count(),
    }


def _pick_egress_proxy(exclude: Optional[set] = None) -> Optional[str]:
    global _PROXY_RR_IDX
    with _IP_LOCK:
        if not _PROXY_LIST_CACHE:
            return None
        n = len(_PROXY_LIST_CACHE)
        for step in range(n):
            idx = (_PROXY_RR_IDX + step) % n
            cand = _PROXY_LIST_CACHE[idx]
            if exclude and cand in exclude:
                continue
            _PROXY_RR_IDX = (idx + 1) % n
            return cand
        _PROXY_RR_IDX = (_PROXY_RR_IDX + 1) % n
        return _PROXY_LIST_CACHE[0]


def get_shared_generator_pool() -> ThreadPoolExecutor:
    global _SHARED_GEN_POOL
    with _POOL_LOCK:
        if _SHARED_GEN_POOL is None:
            _SHARED_GEN_POOL = ThreadPoolExecutor(
                max_workers=GEN_MAX_WORKERS,
                thread_name_prefix="abir_gen",
            )
        return _SHARED_GEN_POOL


def _build_session(proxy_url: Optional[str] = None) -> requests.Session:
    s = requests.Session()
    adapter = HTTPAdapter(pool_connections=8, pool_maxsize=8, max_retries=0)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    if proxy_url:
        s.proxies.update({"http": proxy_url, "https": proxy_url})
    return s


def _make_msdk_ua(lang: str = "bn", region: str = "BD", game_version: str = Config.GAME_VERSION) -> str:
    model, android_ver = random.choice(DEVICE_MODELS)
    return f"GarenaMSDK/4.0.44({model};Android {android_ver};{lang};{region.upper()};app {game_version} {Config.GAME_VERSION_CODE};)"


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def encode_varint(n: int) -> bytes:
    if n < 0:
        return b""
    res = bytearray()
    while True:
        towrite = n & 0x7F
        n >>= 7
        if n:
            res.append(towrite | 0x80)
        else:
            res.append(towrite)
            break
    return bytes(res)


def decode_varint(data: bytes, offset: int) -> Tuple[Optional[int], int]:
    result = 0
    shift = 0
    while offset < len(data):
        b = data[offset]
        offset += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, offset
        shift += 7
        if shift > 64:
            return None, offset
    return None, offset


def decode_protobuf_dict(data: bytes) -> dict:
    result: Dict[str, Any] = {}
    offset = 0
    while offset < len(data):
        tag, offset = decode_varint(data, offset)
        if tag is None:
            break
        wire_type = tag & 0x07
        field_num = str(tag >> 3)
        if wire_type == 0:
            val, offset = decode_varint(data, offset)
            result[field_num] = {"type": "int", "data": val}
        elif wire_type == 2:
            length, offset = decode_varint(data, offset)
            if length is None or offset + length > len(data):
                break
            val_bytes = data[offset:offset + length]
            offset += length
            try:
                result[field_num] = {"type": "str", "data": val_bytes.decode("utf-8")}
            except Exception:
                result[field_num] = {"type": "bytes", "data": val_bytes}
        elif wire_type == 1:
            offset += 8
        elif wire_type == 5:
            offset += 4
        else:
            break
    return result


def create_proto(fields: Dict[Any, Any]) -> bytes:
    buf = bytearray()
    for fn in sorted(int(k) for k in fields.keys()):
        value = fields[fn] if fn in fields else fields.get(str(fn))
        if value is None:
            continue
        if isinstance(value, bool):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(int(value)))
        elif isinstance(value, int):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(value))
        elif isinstance(value, str):
            enc = value.encode("utf-8")
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(enc)))
            buf.extend(enc)
        elif isinstance(value, (bytes, bytearray)):
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(value)))
            buf.extend(value)
        elif isinstance(value, dict):
            sub = create_proto(value)
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(sub)))
            buf.extend(sub)
    return bytes(buf)


_FIELD_102_BYTES = create_proto({8: 3602980918476556118})


def _save_device_entries(uid_keys: List[str], device_id: str, client_ip: str, dev_tuple: Optional[Tuple[str, str, str, str]] = None) -> None:
    model, sys_sw, gpu_r, gpu_v = dev_tuple or random.choice(DEVICES)
    brand = model.split()[0] if model else "Xiaomi"
    entry = {
        "unique_device_id": device_id,
        "client_ip": client_ip,
        "brand": brand,
        "model": model,
        "gpu_renderer": gpu_r,
        "gpu_version": gpu_v,
        "system_software": sys_sw,
    }
    if db is not None and hasattr(db, "db_device_set"):
        for k in uid_keys:
            if k:
                try:
                    db.db_device_set(str(k), entry)
                except Exception:
                    pass
    with _FILE_LOCK:
        try:
            devs = {}
            if os.path.exists(DEVICES_FILE):
                try:
                    with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                        d = json.load(f)
                        if isinstance(d, dict):
                            devs = d
                except Exception:
                    devs = {}
            for k in uid_keys:
                if k:
                    devs[str(k)] = dict(entry)
            if len(devs) > 2000:
                keys_keep = list(devs.keys())[-2000:]
                devs = {k: devs[k] for k in keys_keep}
            tmp = DEVICES_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(devs, f, indent=2)
            os.replace(tmp, DEVICES_FILE)
        except Exception:
            pass


def _save_device_entry(uid_key: str, device_id: str, client_ip: str, dev_tuple: Optional[Tuple[str, str, str, str]] = None) -> None:
    _save_device_entries([uid_key], device_id, client_ip, dev_tuple=dev_tuple)


SUPERSCRIPT_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"


def normalize_name_prefix(prefix: Optional[str]) -> str:
    cleaned = str(prefix or "").replace(" ", "").strip()[:6]
    return cleaned if cleaned else "TANVIR"


def generate_random_name(prefix: str = "TANVIR") -> str:
    base = normalize_name_prefix(prefix)
    suffix = "".join(random.choices(SUPERSCRIPT_DIGITS, k=5))
    return f"{base}{suffix}"


PASSWORD_BASE = "ABIR_OFFICIAL_"


def generate_password() -> str:
    chars = string.digits + string.ascii_uppercase
    return PASSWORD_BASE + "".join(secrets.choice(chars) for _ in range(10))


def fetch_version_config(region: str = "BD", session: Optional[requests.Session] = None) -> Tuple[str, str, str, str, str]:
    reg = str(region or "BD").upper()
    now = time.time()
    with _CACHE_LOCK:
        cached = _VERSION_CONFIG_CACHE.get(reg)
        if cached and (now - cached[0]) < _VERSION_CACHE_TTL:
            return cached[1]

    with _VER_FETCH_LOCK:
        now = time.time()
        with _CACHE_LOCK:
            cached = _VERSION_CONFIG_CACHE.get(reg)
            if cached and (now - cached[0]) < _VERSION_CACHE_TTL:
                return cached[1]

        app_version = "1.134.1"
        s = session or _build_session()
        own_session = session is None
        try:
            try:
                ps = s.get(
                    "https://play.google.com/store/apps/details?id=com.dts.freefireth&hl=en&gl=US",
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=(2.0, 2.5),
                    verify=False,
                )
                if ps.status_code == 200:
                    matches = re.findall(r'\[\[\["(\d+\.\d+\.\d+)"\]\]', ps.text)
                    if matches:
                        best = max(matches, key=lambda v: tuple(int(x) for x in v.split(".")))
                        if tuple(int(x) for x in best.split(".")) >= (1, 134, 1):
                            app_version = best
            except Exception:
                pass

            lang = Config.REGION_LANG.get(reg, "en")
            url = (
                f"https://version.ggwhitehawk.com/live/ver.php?version={app_version}"
                f"&lang={lang}&device=android&channel=android&appstore=googleplay"
                f"&region={reg}&whitelist_version=1.3.0&whitelist_sp_version=1.0.0"
            )
            res = (Config.RELEASE_VER, Config.GAME_VERSION, "https://loginbp.ppmainecoonghj.com/", "https://100067.connect.garena.com", app_version)
            fetched_ok = False
            for _ in range(2):
                try:
                    r = s.get(url, timeout=(3.5, 5.0), verify=False)
                    if r.status_code == 200:
                        j = r.json()
                        server_url = j.get("server_url") or "https://loginbp.ppmainecoonghj.com/"
                        if not str(server_url).startswith(("http://", "https://")):
                            server_url = "https://" + str(server_url)
                        remote_version = j.get("remote_version") or Config.GAME_VERSION
                        latest_release = j.get("latest_release_version") or Config.RELEASE_VER
                        gops = [u.strip() for u in str(j.get("gop_url", "")).split(";") if u.strip()]
                        gop_1 = gops[0] if gops else "https://100067.connect.garena.com"
                        if not str(gop_1).startswith(("http://", "https://")):
                            gop_1 = "https://" + str(gop_1)
                        if j.get("vercfg_sign"):
                            _VERCFG_SIGN_CACHE[reg] = str(j["vercfg_sign"])
                        res = (str(latest_release), str(remote_version), str(server_url), str(gop_1), app_version)
                        fetched_ok = True
                        break
                except Exception:
                    time.sleep(0.2)

            with _CACHE_LOCK:
                ts_store = now if fetched_ok else (now - _VERSION_CACHE_TTL + 120.0)
                _VERSION_CONFIG_CACHE[reg] = (ts_store, res)
            return res
        finally:
            if own_session:
                try:
                    s.close()
                except Exception:
                    pass


_REAL_CLIENT_PROFILE = {
    8:  "Android OS 10 / API-29 (QQ3A.200805.001/135998ea76)",
    9:  "Handheld",
    12: 1666,
    13: 750,
    14: "400",
    15: "ARM64 FP ASIMD AES | 2304 | 8",
    16: 5602,
    17: "Adreno (TM) 618",
    18: "OpenGL ES 3.2 V@415.0 (GIT@29668c6, I386ada412e, 1599643163) (Date:09/09/20)",
    24: "Handheld",
    25: "Xiaomi POCO X3",
    57: "7428b253defc164018c604a1ebbfebdf",
    60: 107339,
    61: 98183,
    62: 2477,
    63: 673,
    64: 98311,
    65: 107339,
    66: 98311,
    67: 107339,
    74: "/data/app/com.dts.freefireth-cXks8_q21Wm61sLpm1Mwkw==/lib/arm64",
    77: "b8e0cd5e295eee42f5860d3c86e483dd|/data/app/com.dts.freefireth-cXks8_q21Wm61sLpm1Mwkw==/base.apk",
    90: "Mymensingh",
    91: "H",
    94: "KqsHTwUcsotzm7T5wpHoa7zprR/0nb96MPMDflVhet3xaqMVtM9nR8cyff0bn0DL/AqN+M57YFwW+60+kUocBgoAwICMqslgRX9NHghmHqoVcF9O",
    96: '{"cur_rate":[50,30,60,90,120],"support_etc2":false}',
    104: 25589,
    105: 1,
    106: "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|a4332cb1c1a84e51dd77441e4856ed5a",
    107: DEFAULT_VERCFG_SIGN,
}


def build_login_and_data_payloads(
    access_token: str, open_id: str, platform: Any, game_version: str,
    lang_code: str = "en", region: str = "BD", client_ip: Optional[str] = None,
    device_id: Optional[str] = None, device_profile: Optional[Dict[str, Any]] = None
) -> Tuple[bytes, bytes]:
    device_id = device_id or f"Google|{uuid.uuid4()}"
    plat_str = str(platform)
    plat_int = int(platform) if str(platform).isdigit() else 4
    now_str_val = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    reg_upper = region.upper()
    if not client_ip or client_ip == "direct":
        ip_pool = REGIONAL_IPS.get(reg_upper, REGIONAL_IPS["BD"])
        client_ip = random.choice(ip_pool)

    major_login = dict(_REAL_CLIENT_PROFILE)
    area_city, area_state = random.choice(REGIONAL_AREAS.get(reg_upper, REGIONAL_AREAS["BD"]))
    major_login[90] = area_city
    major_login[91] = area_state
    major_login[107] = _VERCFG_SIGN_CACHE.get(reg_upper, DEFAULT_VERCFG_SIGN)
    if isinstance(device_profile, dict):
        if device_profile.get("system_software"):
            major_login[8] = str(device_profile["system_software"])
        if device_profile.get("gpu_renderer"):
            major_login[17] = str(device_profile["gpu_renderer"])
        if device_profile.get("gpu_version"):
            major_login[18] = str(device_profile["gpu_version"])
        if device_profile.get("model"):
            major_login[25] = str(device_profile["model"])
    major_login.update({
        3:   now_str_val,
        4:   "free fire",
        5:   1 if plat_str in ("1", "4") else plat_int,
        7:   str(game_version),
        11:  "WIFI",
        19:  device_id,
        20:  client_ip,
        21:  lang_code,
        22:  str(open_id),
        23:  plat_str,
        26:  reg_upper,
        29:  str(access_token),
        30:  1,
        42:  "WIFI",
        73:  2,
        76:  1,
        78:  3,
        79:  2,
        81:  "64",
        83:  Config.GAME_VERSION_CODE,
        85:  3,
        86:  "OpenGLES2",
        87:  4095,
        88:  plat_int,
        92:  random.randint(5000, 9000),
        93:  "android",
        95:  111207,
        97:  1,
        98:  1,
        99:  plat_str,
        100: plat_str,
        102: _FIELD_102_BYTES,
    })

    get_login_data = dict(major_login)
    get_login_data[99] = "0"
    get_login_data[103] = 1

    cipher1 = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
    enc_ml = cipher1.encrypt(pad(create_proto(major_login), AES.block_size))

    cipher2 = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
    enc_ld = cipher2.encrypt(pad(create_proto(get_login_data), AES.block_size))

    return enc_ml, enc_ld


def apply_account_bio(jwt_token: str, server_url: str, bio_text: str, release_ver: str = Config.RELEASE_VER, session: Optional[requests.Session] = None) -> bool:
    cli = GarenaClient(session=session)
    try:
        return cli.update_bio(bio_text, jwt_token, server_url, release_version=release_ver)
    finally:
        if session is None:
            try:
                cli.session.close()
            except Exception:
                pass


class GarenaClient:
    def __init__(self, session: Optional[requests.Session] = None, proxy_url: Optional[str] = None):
        self.proxy_url = proxy_url
        self.session = session or _build_session(proxy_url=proxy_url)
        self.last_error: str = ""
        self.last_rate_limited: bool = False

    def switch_proxy(self, new_proxy: Optional[str]) -> None:
        self.proxy_url = new_proxy
        if new_proxy:
            self.session.proxies.update({"http": new_proxy, "https": new_proxy})
        else:
            self.session.proxies.clear()

    def register_account(
        self,
        password: str,
        gop_url: str,
        app_version: str,
        release_version: str = Config.RELEASE_VER,
        game_version: str = Config.GAME_VERSION,
        lang: str = "bn",
        region: str = "BD",
        retries: Optional[int] = None,
    ) -> Optional[int]:
        urls = [Config.URL_GUEST_REGISTER]
        if gop_url and "connect.garena.com" in str(gop_url):
            alt = f"{str(gop_url).rstrip('/')}/api/v2/oauth/guest:register"
            if alt not in urls:
                urls.append(alt)

        body = {
            "password": password,
            "app_id": Config.APP_ID,
            "client_type": 2,
            "source": 2,
        }
        data_str = json.dumps(body, separators=(",", ":"))
        sig = hmac.new(Config.API_SECRET_KEY.encode(), data_str.encode(), hashlib.sha256).hexdigest()

        if retries is None:
            p_cnt = get_proxy_count()
            retries = min(4, p_cnt + 1) if p_cnt > 0 else 2

        bad_proxies = set()
        self.last_rate_limited = False
        self.last_error = ""

        for attempt in range(retries):
            if not self.proxy_url:
                allowed, rem = _acquire_direct_register_slot()
                if not allowed:
                    self.last_rate_limited = True
                    self.last_error = f"Rate-limited (429): wait {rem}s or configure proxies"
                    return None
                with _DIRECT_SEM:
                    res_uid, retry_after = self._send_register_once(
                        urls[attempt % len(urls)], data_str, sig, lang, region, game_version, app_version, release_version
                    )
            else:
                res_uid, retry_after = self._send_register_once(
                    urls[attempt % len(urls)], data_str, sig, lang, region, game_version, app_version, release_version
                )

            if isinstance(res_uid, int):
                if not self.proxy_url:
                    _report_direct_register_ok()
                return res_uid

            err_low = self.last_error.lower()
            is_rate = ("429" in err_low or "1006" in err_low or "too_many_requests" in err_low)
            is_proxy_fail = ("proxy" in err_low or "timed out" in err_low or "connection" in err_low)

            if self.proxy_url and (is_rate or is_proxy_fail or "503" in err_low):
                bad_proxies.add(self.proxy_url)
                nxt = _pick_egress_proxy(exclude=bad_proxies)
                if nxt and nxt not in bad_proxies:
                    self.switch_proxy(nxt)
                    continue
                if is_proxy_fail:
                    self.switch_proxy(None)
                    continue

            if is_rate:
                self.last_rate_limited = True
                if not self.proxy_url:
                    rem = _report_direct_register_429(retry_after)
                    self.last_error = f"Garena HTTP 429 rate-limit: wait {rem}s before retrying"
                # Fail fast on 429 instead of sleeping for minutes and starving threads
                return None

            if attempt + 1 < retries:
                time.sleep(0.45 * (attempt + 1))

        return None

    def _send_register_once(
        self, url: str, data_str: str, sig: str, lang: str, region: str,
        game_version: str, app_version: str, release_version: str
    ) -> Tuple[Optional[int], Optional[str]]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": _make_msdk_ua(lang=lang, region=region, game_version=game_version or app_version),
            "X-GA-SV": str(int(time.time())),
            "ReleaseVersion": str(release_version or Config.RELEASE_VER),
            "Authorization": f"Signature {sig}",
        }
        try:
            resp = self.session.post(url, headers=headers, data=data_str, verify=False, timeout=(5, 8))
            if resp.status_code == 200:
                rj = resp.json()
                uid = (rj.get("data") or {}).get("uid") or rj.get("uid")
                if uid:
                    return int(uid), None
                err_c = rj.get("error") or rj.get("code") or ""
                self.last_error = f"guest:register missing uid ({err_c}): {str(rj)[:120]}"
                return None, None
            ra = resp.headers.get("Retry-After")
            self.last_error = f"guest:register HTTP {resp.status_code}: {resp.text[:120]}"
            return None, ra
        except Exception as exc:
            self.last_error = f"guest:register exc: {str(exc)[:120]}"
            return None, None

    def grant_token(
        self,
        uid: int,
        password: str,
        gop_url: str,
        app_version: str,
        release_version: str = Config.RELEASE_VER,
        game_version: str = Config.GAME_VERSION,
        lang: str = "bn",
        region: str = "BD",
        retries: int = 3,
    ) -> Optional[Dict[str, Any]]:
        urls = [Config.URL_TOKEN_GRANT]
        if gop_url and "connect.garena.com" in str(gop_url):
            alt = f"{str(gop_url).rstrip('/')}/api/v2/oauth/guest/token:grant"
            if alt not in urls:
                urls.append(alt)

        body = {
            "uid": uid,
            "password": password,
            "client_id": Config.APP_ID,
            "client_secret": Config.CLIENT_SECRET,
            "client_type": 2,
            "response_type": "token",
        }
        bad_proxies = set()
        for attempt in range(retries):
            url = urls[attempt % len(urls)]
            headers = {
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": _make_msdk_ua(lang=lang, region=region, game_version=game_version or app_version),
                "X-GA-SV": str(int(time.time())),
                "ReleaseVersion": str(release_version or Config.RELEASE_VER),
            }
            try:
                resp = self.session.post(url, headers=headers, json=body, verify=False, timeout=(5, 8))
                if resp.status_code == 200:
                    rj = resp.json()
                    data = rj.get("data", {})
                    if "open_id" in data and "access_token" in data:
                        return data
                    self.last_error = f"token:grant missing fields: {str(rj)[:120]}"
                else:
                    self.last_error = f"token:grant HTTP {resp.status_code}: {resp.text[:120]}"
            except Exception as exc:
                self.last_error = f"token:grant exc: {str(exc)[:120]}"

            err_low = self.last_error.lower()
            is_rate = ("429" in err_low or "1006" in err_low or "too_many_requests" in err_low)
            if self.proxy_url and (is_rate or "proxy" in err_low or "timed out" in err_low):
                bad_proxies.add(self.proxy_url)
                nxt = _pick_egress_proxy(exclude=bad_proxies)
                if nxt and nxt not in bad_proxies:
                    self.switch_proxy(nxt)
                    continue
                if "proxy" in err_low or "timed out" in err_low:
                    self.switch_proxy(None)
                    continue
            if is_rate:
                self.last_rate_limited = True
                return None
            if attempt + 1 < retries:
                time.sleep(0.45 * (attempt + 1))
        return None

    def major_register(
        self, release_v: str, access_token: str, open_id: str, name: str,
        game_version: str, login_url: str, lang: str = "en", retries: int = 3
    ) -> bool:
        url = f"{login_url.rstrip('/')}/MajorRegister"
        field14 = bytes(ord(c) ^ KEYSTREAM[i % 32] for i, c in enumerate(open_id))
        fields = {
            1: name,
            2: access_token,
            3: open_id,
            5: 102000007,
            6: 4,
            7: 1,
            13: 1,
            14: field14,
            15: lang,
            16: 2,
            20: game_version,
            21: 1,
            22: FIELD_22,
        }
        proto = create_proto(fields)
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))

        for attempt in range(retries):
            hdrs = {
                "Accept": "*/*",
                "Accept-Encoding": "deflate, gzip",
                "Authorization": "Bearer ",
                "Content-Type": "application/x-www-form-urlencoded",
                "ReleaseVersion": str(release_v),
                "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                "X-GA": "v1 1",
                "X-GA-SV": str(int(time.time())),
                "X-Unity-Version": Config.UNITY_VERSION,
            }
            try:
                resp = self.session.post(url, headers=hdrs, data=payload, verify=False, timeout=(5, 8))
                if resp.status_code == 200:
                    return True
                self.last_error = f"MajorRegister HTTP {resp.status_code}"
            except Exception as exc:
                self.last_error = f"MajorRegister exc: {str(exc)[:100]}"
            if attempt + 1 < retries:
                time.sleep(0.25 * (attempt + 1))
        return False

    def major_login(self, payload: bytes, login_url: str, release_version: str, retries: int = 3) -> Optional[Dict[str, Any]]:
        url = f"{login_url.rstrip('/')}/MajorLogin"
        host = login_url.replace("https://", "").replace("http://", "").split("/")[0] or "loginbp.ppmainecoonghj.com"
        for attempt in range(retries):
            hdrs = {
                "Host": host,
                "Accept": "*/*",
                "Accept-Encoding": "deflate, gzip",
                "Authorization": "Bearer ",
                "Content-Type": "application/x-www-form-urlencoded",
                "ReleaseVersion": str(release_version),
                "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                "X-GA": "v1 1",
                "X-GA-SV": str(int(time.time())),
                "X-Unity-Version": Config.UNITY_VERSION,
            }
            try:
                resp = self.session.post(url, headers=hdrs, data=payload, verify=False, timeout=(5, 8))
                if resp.status_code != 200 or len(resp.content) < 40:
                    self.last_error = f"MajorLogin HTTP {resp.status_code} len={len(resp.content)}"
                    if attempt + 1 < retries:
                        time.sleep(0.25 * (attempt + 1))
                    continue
                if b"Protection Bypass" in resp.content or b"account banned" in resp.content.lower():
                    self.last_error = "MajorLogin blocked/banned response"
                    return None
                best = None
                best_score = -1
                best_off = 0
                for offset in [0, 64, 48, 32, 80, 16, 128, 8, 96, 60, 56, 40, 24, 20, 12, 4]:
                    if offset >= len(resp.content):
                        continue
                    cb = resp.content[offset:]
                    cand = decode_protobuf_dict(cb)
                    if not cand:
                        continue
                    keys = set(cand.keys())
                    has_jwt = ("8" in keys) or (8 in keys)
                    has_url = ("10" in keys) or (10 in keys)
                    score = len(cand) + (100 if has_jwt else 0) + (50 if has_url else 0)
                    if score > best_score:
                        best = cand
                        best_score = score
                        best_off = offset
                    if has_jwt and has_url:
                        break
                if best and (("8" in best) or (8 in best)):
                    best["__RAW_HEX__"] = resp.content.hex()
                    best["__OFFSET__"] = best_off
                    return best
                self.last_error = "MajorLogin protobuf missing JWT"
            except Exception as exc:
                self.last_error = f"MajorLogin exc: {str(exc)[:100]}"
            if attempt + 1 < retries:
                time.sleep(0.25 * (attempt + 1))
        return None

    def choose_region(self, region: str, jwt_token: str, login_url: str, release_version: str, retries: int = 2) -> bool:
        region_code = region.upper()
        url = f"{login_url.rstrip('/')}/ChooseRegion"
        proto = create_proto({1: region_code})
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        for attempt in range(retries):
            hdrs = {
                "Accept-Encoding": "gzip",
                "Authorization": f"Bearer {jwt_token}",
                "Connection": "Keep-Alive",
                "Content-Type": "application/x-www-form-urlencoded",
                "ReleaseVersion": str(release_version),
                "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                "X-GA": "v1 1",
                "X-GA-SV": str(int(time.time())),
                "X-Unity-Version": Config.UNITY_VERSION,
            }
            try:
                r = self.session.post(url, data=payload, headers=hdrs, verify=False, timeout=(4, 6))
                if r.status_code == 200:
                    return True
            except Exception:
                pass
            if attempt + 1 < retries:
                time.sleep(0.2 * (attempt + 1))
        return False

    def choose_newbie_choice(self, access_token: str, jwt_token: str, login_url: str, release_version: str) -> bool:
        auth_token = jwt_token or access_token
        proto = create_proto({1: 1, 2: 1, 3: 1})
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        url = f"{login_url.rstrip('/')}/ChooseNewbieChoice"
        hdrs = {
            "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "Authorization": f"Bearer {auth_token}",
            "X-GA": "v1 1",
            "X-GA-SV": str(int(time.time())),
            "ReleaseVersion": str(release_version),
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Unity-Version": Config.UNITY_VERSION,
        }
        try:
            r = self.session.post(url, headers=hdrs, data=payload, verify=False, timeout=(4, 6))
            return r.status_code == 200
        except Exception:
            return False

    def update_bio(self, bio_text: str, jwt_token: str, server_url: str, release_version: str = Config.RELEASE_VER) -> bool:
        clean_bio = str(bio_text or "").strip()[:60]
        if not clean_bio or not jwt_token or not server_url:
            return False
        base = server_url.rstrip("/")
        url = f"{base}/UpdateSocialBasicInfo"
        proto = create_proto({2: 1, 8: 1, 9: clean_bio})
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        hdrs = {
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "Authorization": f"Bearer {jwt_token}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Host": base.replace("https://", "").replace("http://", "").split("/")[0],
            "ReleaseVersion": str(release_version),
            "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "X-GA": "v1 1",
            "X-GA-SV": str(int(time.time())),
            "X-Unity-Version": Config.UNITY_VERSION,
        }
        try:
            r = self.session.post(url, headers=hdrs, data=payload, verify=False, timeout=(4, 6))
            return r.status_code == 200
        except Exception:
            return False

    def join_clan_detailed(self, clan_id: Any, jwt_token: str, server_url: str, release_version: str = Config.RELEASE_VER) -> Tuple[bool, str]:
        cid_str = str(clan_id or "").strip()
        if not cid_str.isdigit() or not jwt_token or not server_url:
            return False, "invalid params"
        base = server_url.rstrip("/")
        cid_int = int(cid_str)
        if reqClan_pb2 is not None:
            try:
                msg = reqClan_pb2.MyMessage()
                msg.field_1 = cid_int
                proto = msg.SerializeToString()
            except Exception:
                proto = create_proto({1: cid_int})
        else:
            proto = create_proto({1: cid_int})

        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        hdrs = {
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "Authorization": f"Bearer {jwt_token}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Host": base.replace("https://", "").replace("http://", "").split("/")[0],
            "ReleaseVersion": str(release_version),
            "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "X-GA": "v1 1",
            "X-GA-SV": str(int(time.time())),
            "X-Unity-Version": Config.UNITY_VERSION,
        }
        last_status = "no response"
        for endpoint in ("/RequestJoinClan", "/ApplyJoinClan"):
            for _ in range(2):
                try:
                    r = self.session.post(f"{base}{endpoint}", headers=hdrs, data=payload, verify=False, timeout=(5, 7))
                    if r.status_code == 200:
                        return True, f"HTTP 200 ({endpoint})"
                    last_status = f"HTTP {r.status_code} ({endpoint})"
                except Exception as exc:
                    last_status = str(exc)[:60]
                    time.sleep(0.2)
        return False, last_status

    def join_clan(self, clan_id: Any, jwt_token: str, server_url: str, release_version: str = Config.RELEASE_VER) -> bool:
        ok, _ = self.join_clan_detailed(clan_id, jwt_token, server_url, release_version)
        return ok

    def get_login_data(self, payload: bytes, jwt_token: str, server_url: str, release_version: str) -> Optional[Dict[str, Any]]:
        base = server_url.rstrip("/")
        url = f"{base}/GetLoginData"
        hdrs = {
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "Authorization": f"Bearer {jwt_token}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Host": base.replace("https://", "").replace("http://", "").split("/")[0],
            "ReleaseVersion": str(release_version),
            "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "X-GA": "v1 1",
            "X-GA-SV": str(int(time.time())),
            "X-Unity-Version": Config.UNITY_VERSION,
            "X-EP-Counter": "1",
        }
        try:
            resp = self.session.post(url, headers=hdrs, data=payload, verify=False, timeout=(5, 8))
            if resp.status_code != 200 or len(resp.content) < 50:
                return None
            for off in [0, 64, 48, 32, 16, 8, 4]:
                if off >= len(resp.content):
                    continue
                cand = decode_protobuf_dict(resp.content[off:])
                if cand and ("6" in cand or 6 in cand or "7" in cand or 7 in cand):
                    return cand
            return None
        except Exception:
            return None


def _save_account_record(data: Dict[str, Any], output_filename: Optional[str] = None) -> None:
    if db is not None and hasattr(db, "upsert_generated_account"):
        try:
            db.upsert_generated_account(data)
        except Exception:
            pass
    filename = output_filename or Config.ACCOUNTS_FILE
    with _FILE_LOCK:
        existing = []
        if os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    content = json.load(f)
                    if isinstance(content, list):
                        existing = content
            except Exception:
                existing = []
        for acc in existing:
            if str(acc.get("uid")) == str(data.get("uid")):
                return
        existing.append(data)
        if len(existing) > 2000:
            existing = existing[-2000:]
        try:
            tmp = filename + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(existing, f, indent=2)
            os.replace(tmp, filename)
        except Exception:
            pass


class AccountGenerator:
    last_rate_limited: bool = False
    last_error: str = ""

    @classmethod
    def create_one(
        cls,
        region: str = "BD",
        prefix: str = "TANVIR",
        session: Optional[requests.Session] = None,
        custom_password: Optional[str] = None,
        output_filename: Optional[str] = None,
        active_mode: bool = True,
        bio: Optional[str] = None,
        clan_id: Optional[str] = None,
        error_out: Optional[List[str]] = None,
        proxy_url: Optional[str] = None,
        owner_username: str = "",
        group_id: str = "",
    ) -> Optional[Dict[str, Any]]:
        chosen_proxy = proxy_url if proxy_url is not None else _pick_egress_proxy()
        own_session = session is None
        sess = session or _build_session(proxy_url=chosen_proxy)
        api = GarenaClient(sess, proxy_url=chosen_proxy)

        def _gd(rj, k):
            if not rj:
                return None
            v = rj.get(str(k))
            if isinstance(v, dict) and "data" in v:
                return v["data"]
            if k in rj and not isinstance(rj[k], dict):
                return rj[k]
            if isinstance(v, dict):
                return v.get("data")
            return None

        try:
            reg_upper = str(region or "BD").upper()
            release_v, game_version, login_url, gop_url, app_version = fetch_version_config(reg_upper, api.session)
            lang = Config.REGION_LANG.get(reg_upper, "en")
            clean_prefix = normalize_name_prefix(prefix)
            clean_bio = str(bio or "").strip()[:60] or None

            for _attempt in range(2):
                try:
                    password = custom_password or generate_password()

                    uid = api.register_account(
                        password, gop_url, app_version,
                        release_version=release_v, game_version=game_version, lang=lang, region=reg_upper
                    )
                    if api.last_rate_limited:
                        cls.last_rate_limited = True
                    if not uid:
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        # Never loop if upstream 429 rate-limited us
                        if api.last_rate_limited:
                            return None
                        continue

                    tok = api.grant_token(
                        uid, password, gop_url, app_version,
                        release_version=release_v, game_version=game_version, lang=lang, region=reg_upper
                    )
                    if not tok:
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        if api.last_rate_limited:
                            cls.last_rate_limited = True
                            return None
                        continue

                    open_id = tok["open_id"]
                    access_token = tok["access_token"]
                    platform = tok.get("platform", 4)
                    client_ip = random.choice(REGIONAL_IPS.get(reg_upper, REGIONAL_IPS["BD"]))
                    device_id = f"Google|{uuid.uuid4()}"
                    dev_tuple = random.choice(DEVICES)
                    dev_prof = {
                        "model": dev_tuple[0],
                        "system_software": dev_tuple[1],
                        "gpu_renderer": dev_tuple[2],
                        "gpu_version": dev_tuple[3],
                    }
                    _save_device_entries([str(uid), str(open_id)], device_id, client_ip, dev_tuple=dev_tuple)

                    nick = generate_random_name(clean_prefix)
                    mreg_ok = False
                    for _nick_try in range(3):
                        nick = generate_random_name(clean_prefix)
                        if api.major_register(release_v, access_token, open_id, nick, game_version, login_url, lang):
                            mreg_ok = True
                            break
                        time.sleep(0.2)
                    if not mreg_ok:
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        continue

                    res_json = None
                    login_payload = b""
                    for _login_att in range(3):
                        mp, lp = build_login_and_data_payloads(
                            access_token, open_id, platform, game_version, lang, reg_upper, client_ip, device_id=device_id, device_profile=dev_prof
                        )
                        res_json = api.major_login(mp, login_url, release_v)
                        if res_json and (("8" in res_json) or (8 in res_json)):
                            login_payload = lp
                            break
                        time.sleep(0.2)

                    if not res_json:
                        cls.last_error = api.last_error or "MajorLogin failed"
                        if error_out is not None and api.last_error:
                            error_out.append(api.last_error)
                        continue

                    jwt_token = _gd(res_json, 8)
                    server_url_raw = _gd(res_json, 10)
                    account_id = _gd(res_json, 1)

                    if not jwt_token:
                        cls.last_error = "Missing JWT token in MajorLoginRes"
                        if error_out is not None:
                            error_out.append(cls.last_error)
                        continue

                    if not server_url_raw:
                        api.choose_region(reg_upper, jwt_token, login_url, release_v)
                        for _login_att2 in range(3):
                            mp2, lp2 = build_login_and_data_payloads(
                                access_token, open_id, platform, game_version, lang, reg_upper, client_ip, device_id=device_id, device_profile=dev_prof
                            )
                            res_json2 = api.major_login(mp2, login_url, release_v)
                            if res_json2 and (("10" in res_json2) or (10 in res_json2)):
                                res_json = res_json2
                                login_payload = lp2
                                break
                            time.sleep(0.2)

                        jwt_token = _gd(res_json, 8) or jwt_token
                        server_url_raw = _gd(res_json, 10)
                        account_id = _gd(res_json, 1) or account_id

                    if not server_url_raw:
                        cls.last_error = "Missing server_url after ChooseRegion"
                        if error_out is not None:
                            error_out.append(cls.last_error)
                        continue
                    if reg_upper == "IND" and ("client.ind.freefiremobile.com" in str(server_url_raw) or "ppmainecoonghj.com" in str(server_url_raw)):
                        server_url_raw = "https://clientbp.freefireind.in"

                    server_time = _gd(res_json, 21)
                    aes_ak = _gd(res_json, 22)
                    iv_i = _gd(res_json, 23)
                    if "__RAW_HEX__" in res_json and "__OFFSET__" in res_json:
                        try:
                            _raw = bytes.fromhex(res_json["__RAW_HEX__"])[int(res_json["__OFFSET__"]):]
                            _off = 0
                            _rf = {}
                            while _off < len(_raw):
                                _tag, _off = decode_varint(_raw, _off)
                                if _tag is None:
                                    break
                                _fn, _wt = _tag >> 3, _tag & 7
                                if _wt == 0:
                                    _, _off = decode_varint(_raw, _off)
                                elif _wt == 2:
                                    _ln, _off = decode_varint(_raw, _off)
                                    if _ln is None or _off + _ln > len(_raw):
                                        break
                                    _rf[_fn] = _raw[_off:_off + _ln]
                                    _off += _ln
                                elif _wt == 1:
                                    _off += 8
                                elif _wt == 5:
                                    _off += 4
                                else:
                                    break
                            if isinstance(_rf.get(22), (bytes, bytearray)) and len(_rf[22]) == 16:
                                aes_ak = _rf[22]
                            if isinstance(_rf.get(23), (bytes, bytearray)) and len(_rf[23]) == 16:
                                iv_i = _rf[23]
                        except Exception:
                            pass
                    ak_hex = (aes_ak.hex() if isinstance(aes_ak, (bytes, bytearray)) else (str(aes_ak).encode("latin1").hex() if isinstance(aes_ak, str) and len(aes_ak) == 16 else (str(aes_ak) if aes_ak else "")))
                    iv_hex = (iv_i.hex() if isinstance(iv_i, (bytes, bytearray)) else (str(iv_i).encode("latin1").hex() if isinstance(iv_i, str) and len(iv_i) == 16 else (str(iv_i) if iv_i else "")))
                    st_val = int(server_time) if (server_time and str(server_time).isdigit()) else int(time.time())

                    level = 1
                    exp = 0
                    func_addrs = "" if reg_upper == "IND" else "202.81.106.94:39699"
                    info_addrs = "" if reg_upper == "IND" else "202.81.106.13:39801"
                    bio_ok = False
                    clan_joined = False

                    if active_mode:
                        try:
                            ld_data = api.get_login_data(login_payload, jwt_token, server_url_raw, release_v)
                            if ld_data:
                                def _gf(f, d=None):
                                    v = ld_data.get(str(f), {}).get("data")
                                    return v if v is not None else d
                                level = int(_gf(6, 2) or 2)
                                exp = int(_gf(7, 48) or 48)
                                nick = _gf(4, nick) or nick
                                func_addrs = _gf(14, func_addrs) or func_addrs
                                info_addrs = _gf(32, info_addrs) or info_addrs
                                acc_id_ld = _gf(1)
                                if acc_id_ld:
                                    account_id = acc_id_ld
                            else:
                                level = 2
                                exp = 48
                        except Exception:
                            level = 2
                            exp = 48

                        try:
                            api.choose_newbie_choice(access_token, jwt_token, login_url, release_v)
                        except Exception:
                            pass

                        if clean_bio:
                            try:
                                bio_ok = api.update_bio(clean_bio, jwt_token, server_url_raw, release_v)
                            except Exception:
                                bio_ok = False

                        if clan_id and str(clan_id).strip().isdigit():
                            for _jc in range(2):
                                try:
                                    clan_joined = api.join_clan(clan_id, jwt_token, server_url_raw, release_v)
                                    if clan_joined:
                                        break
                                except Exception:
                                    clan_joined = False
                                time.sleep(0.25)

                        record = {
                            "uid": str(uid),
                            "password": password,
                            "account_id": str(account_id or ""),
                            "name": nick,
                            "region": reg_upper,
                            "date_created": now_str(),
                            "jwt_token": jwt_token,
                            "server_url": server_url_raw,
                            "functional_addrs": func_addrs,
                            "informational_addrs": info_addrs,
                            "access_token": access_token,
                            "server_time": st_val,
                            "aes_ak": ak_hex,
                            "iv_i": iv_hex,
                            "activation": True,
                            "activated": True,
                            "status": "ACTIVE",
                            "password_source": "custom" if custom_password else "generated",
                            "level": level,
                            "exp": exp,
                            "bio": clean_bio,
                            "bio_status": bio_ok,
                            "clan_joined": clan_joined,
                            "owner_username": owner_username,
                            "clan_id": str(clan_id or ""),
                            "group_id": str(group_id or ""),
                        }
                    else:
                        record = {
                            "uid": str(uid),
                            "password": password,
                            "account_id": str(account_id or ""),
                            "name": nick,
                            "region": reg_upper,
                            "date_created": now_str(),
                            "jwt_token": jwt_token,
                            "server_url": server_url_raw,
                            "functional_addrs": "202.81.106.94:39699",
                            "informational_addrs": "202.81.106.13:39801",
                            "access_token": access_token,
                            "server_time": st_val,
                            "aes_ak": ak_hex,
                            "iv_i": iv_hex,
                            "activation": False,
                            "activated": False,
                            "status": "NON-ACTIVE",
                            "password_source": "custom" if custom_password else "generated",
                            "level": 1,
                            "exp": 0,
                            "bio": clean_bio,
                            "bio_status": False,
                            "clan_joined": False,
                            "owner_username": owner_username,
                            "clan_id": str(clan_id or ""),
                            "group_id": str(group_id or ""),
                        }

                    _save_account_record(record, output_filename)
                    cls.last_error = ""
                    return record

                except Exception as exc:
                    cls.last_error = str(exc)[:120]
                    if error_out is not None:
                        error_out.append(cls.last_error)
                    time.sleep(0.25)

            return None
        finally:
            if own_session:
                try:
                    sess.close()
                except Exception:
                    pass

    @classmethod
    def generate_batch(
        cls,
        count: int = 4,
        region: str = "BD",
        prefix: str = "TANVIR",
        active_mode: bool = True,
        callback=None,
        bio: Optional[str] = None,
        clan_id: Optional[str] = None,
        owner_username: str = "",
        group_id: str = "",
        workers: int = GEN_MAX_WORKERS,
    ) -> List[Dict[str, Any]]:
        cls.last_rate_limited = False
        cls.last_error = ""
        results: List[Dict[str, Any]] = []
        errs: List[str] = []
        cb_lock = threading.Lock()
        done_lock = threading.Lock()
        done_counter = [0]
        clean_prefix = normalize_name_prefix(prefix)
        target_count = max(1, int(count or 4))
        proxy_cnt = get_proxy_count()

        def _emit(msg: str):
            if callback:
                with cb_lock:
                    callback(msg)

        # Fail fast if direct IP is already in active 429 cooldown
        if proxy_cnt == 0:
            rem, msg_cd = get_cooldown_info()
            if rem > 0:
                cls.last_rate_limited = True
                cls.last_error = msg_cd
                _emit(f"[RATE-LIMIT] {msg_cd}")
                return []

        # Pre-warm version config once before parallel workers start
        try:
            fetch_version_config(region)
        except Exception:
            pass

        mode_label = "Active" if active_mode else "Non-Active"
        egress_desc = f"{proxy_cnt} proxies" if proxy_cnt > 0 else "Adaptive Direct"
        _emit(f"Initializing {mode_label} Generator ({target_count} bots, {egress_desc}, Region: {region})...")

        def _worker(slot_num: int) -> Optional[Dict[str, Any]]:
            if cls.last_rate_limited and proxy_cnt == 0:
                return None

            p_url = _pick_egress_proxy()
            sess = _build_session(proxy_url=p_url)
            local_errs: List[str] = []
            try:
                _emit(f"Generating bot #{slot_num} ({clean_prefix}*****)...")
                acc = cls.create_one(
                    region=region, prefix=clean_prefix, session=sess, active_mode=active_mode,
                    bio=bio, clan_id=clan_id, error_out=local_errs, proxy_url=p_url,
                    owner_username=owner_username, group_id=group_id,
                )
                if acc:
                    with done_lock:
                        done_counter[0] += 1
                        cur_done = done_counter[0]
                    j_tag = " | Clan Join Sent" if acc.get("clan_joined") else ""
                    _emit(f"[CREATED_OK] {cur_done}/{target_count} Created: {acc.get('name')} | UID: {acc.get('uid')}{j_tag}")
                    return acc

                reason = local_errs[-1] if local_errs else (cls.last_error or "unknown error")
                # Do NOT retry on direct-IP 429 rate-limit — fail fast so pool doesn't stall
                if cls.last_rate_limited and proxy_cnt == 0:
                    errs.append(reason)
                    return None

                _emit(f"[WARN] Retrying bot #{slot_num} ({reason})...")
                p_url2 = _pick_egress_proxy(exclude={p_url} if p_url else None)
                sess2 = _build_session(proxy_url=p_url2)
                try:
                    retry_acc = cls.create_one(
                        region=region, prefix=clean_prefix, session=sess2, active_mode=active_mode,
                        bio=bio, clan_id=clan_id, error_out=local_errs, proxy_url=p_url2,
                        owner_username=owner_username, group_id=group_id,
                    )
                finally:
                    try:
                        sess2.close()
                    except Exception:
                        pass
                if retry_acc:
                    with done_lock:
                        done_counter[0] += 1
                        cur_done = done_counter[0]
                    j_tag = " | Clan Join Sent" if retry_acc.get("clan_joined") else ""
                    _emit(f"[CREATED_OK] {cur_done}/{target_count} Created: {retry_acc.get('name')} | UID: {retry_acc.get('uid')}{j_tag}")
                    return retry_acc
                if local_errs:
                    errs.append(local_errs[-1])
                return None
            finally:
                try:
                    sess.close()
                except Exception:
                    pass

        pool = get_shared_generator_pool()
        futures = [pool.submit(_worker, idx) for idx in range(1, target_count + 1)]
        for fut in as_completed(futures):
            try:
                acc = fut.result()
                if acc:
                    results.append(acc)
            except Exception as exc:
                errs.append(str(exc)[:120])

        # Single fast top-up pass ONLY if not rate-limited
        missing = target_count - len(results)
        if missing > 0 and not (cls.last_rate_limited and proxy_cnt == 0):
            _emit(f"[RETRY] Topping up {missing} remaining bot(s)...")
            time.sleep(0.8)
            topup_futs = [pool.submit(_worker, len(results) + i + 1) for i in range(missing)]
            for fut in as_completed(topup_futs):
                try:
                    acc = fut.result()
                    if acc and len(results) < target_count:
                        results.append(acc)
                except Exception:
                    pass

        if not results and errs:
            cls.last_error = errs[-1]
            _emit(f"[DIAG] Upstream reason: {errs[-1]}")
        _emit(f"Generated {len(results)}/{target_count} Developer Abir accounts successfully.")
        return results
