# proxy_manager.py  (v2)
# -*- coding: utf-8 -*-
"""
SOCKS5 proxy pool for the bot workers.

* Validation is a raw SOCKS5 handshake + CONNECT (stdlib only, no httpx/socksio needed).
* Candidate lists are cached; known-dead proxies are skipped for a while.
* Concurrent assign calls share ONE fetch (single-flight) and spares are kept.
* Nothing starts at import time; the health monitor starts lazily inside the running loop.
"""
import asyncio
import random
import re
import socket
import struct
import time
import urllib.request
from collections import deque
from typing import Awaitable, Callable, Deque, Dict, List, Optional

# NOTE: these URLs were carried over unchanged; free lists die often, so some may be dead.
PROXY_SOURCES = [
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks5.txt",
    "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies_anonymous/socks5.txt",
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=socks5&timeout=10000&country=all",
    "https://www.proxy-list.download/api/v1/get?type=socks5",
    "https://raw.githubusercontent.com/roosterkid/openproxylist/main/SOCKS5_RAW.txt",
    "https://raw.githubusercontent.com/zloi-user/hideip.me/main/socks5.txt",
    "https://raw.githubusercontent.com/ALIILAPRO/Proxy/main/socks5.txt",
    "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/socks5/data.txt",
]

PROXY_TEST_TIMEOUT = 5.0          # seconds per handshake probe
CHECK_TARGET = ("1.1.1.1", 443)   # IPv4 target used for the SOCKS5 CONNECT probe
VALIDATE_CONCURRENCY = 200
VALIDATE_DEADLINE = 40.0          # max seconds spent validating in one fetch
HEALTH_CHECK_INTERVAL = 30
MAX_FAILURES_BEFORE_DEAD = 2
RAW_CACHE_TTL = 300               # seconds a downloaded candidate list is reused
BAD_TTL = 600                     # seconds a failed proxy is not retried
SPARE_TARGET = 3                  # extra validated proxies kept per fetch

_PROXY_RE = re.compile(r"^(?:socks5h?://)?(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3}):(\d{1,5})$", re.I)


def parse_proxy(token: str) -> Optional[str]:
    """Return a normalized 'ip:port' or None (bad format / private / reserved range)."""
    m = _PROXY_RE.match((token or "").strip())
    if not m:
        return None
    o = [int(x) for x in m.groups()[:4]]
    port = int(m.group(5))
    if any(x > 255 for x in o) or not 1 <= port <= 65535:
        return None
    a, b = o[0], o[1]
    if a in (0, 10, 127) or a >= 224 or (a == 169 and b == 254) \
            or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168):
        return None
    return f"{o[0]}.{o[1]}.{o[2]}.{o[3]}:{port}"


def proxy_url(proxy: str) -> str:
    return f"socks5://{proxy}"


async def socks5_alive(proxy: str, timeout: float = PROXY_TEST_TIMEOUT,
                       target=CHECK_TARGET) -> bool:
    """True if the proxy completes a SOCKS5 no-auth handshake and accepts a CONNECT to target."""
    writer = None
    try:
        host, port_s = proxy.rsplit(":", 1)

        async def _probe() -> bool:
            nonlocal writer
            reader, writer = await asyncio.open_connection(host, int(port_s))
            writer.write(b"\x05\x01\x00")
            await writer.drain()
            if await reader.readexactly(2) != b"\x05\x00":
                return False
            writer.write(b"\x05\x01\x00\x01" + socket.inet_aton(target[0]) + struct.pack(">H", target[1]))
            await writer.drain()
            head = await reader.readexactly(4)
            return head[0] == 5 and head[1] == 0

        return await asyncio.wait_for(_probe(), timeout)
    except Exception:
        return False
    finally:
        if writer is not None:
            try:
                writer.close()
            except Exception:
                pass


async def _fetch_all(urls: List[str], timeout: float = 12.0, max_bytes: int = 4_000_000) -> List[str]:
    try:
        import aiohttp
    except ImportError:
        aiohttp = None

    if aiohttp is not None:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as sess:
            async def one(u: str) -> str:
                try:
                    async with sess.get(u) as r:
                        if r.status != 200:
                            return ""
                        return (await r.content.read(max_bytes)).decode("utf-8", "ignore")
                except Exception:
                    return ""
            return list(await asyncio.gather(*(one(u) for u in urls)))

    def blocking(u: str) -> str:
        try:
            with urllib.request.urlopen(u, timeout=timeout) as r:
                return r.read(max_bytes).decode("utf-8", "ignore")
        except Exception:
            return ""
    return list(await asyncio.gather(*(asyncio.to_thread(blocking, u) for u in urls)))


class ProxyPool:
    def __init__(self):
        self.assignments: Dict[str, str] = {}
        self.used = set()
        self.failures: Dict[str, int] = {}
        self.spare: Deque[str] = deque()
        self._bad: Dict[str, float] = {}
        self._raw: List[str] = []
        self._raw_ts = 0.0
        self._fetch_lock: Optional[asyncio.Lock] = None
        self.monitor_task: Optional["asyncio.Task"] = None
        self.reconnect_callback: Optional[Callable[[str, str], Awaitable[None]]] = None
        self.is_active: Optional[Callable[[str], bool]] = None
        self.log_fn: Callable[[str], None] = print

    # ---- configuration -------------------------------------------------
    def set_logger(self, fn):
        self.log_fn = fn

    def set_reconnect_callback(self, cb):
        self.reconnect_callback = cb

    def set_activity_check(self, fn):
        """fn(uid) -> True while that bot's worker is running; idle assignments get released."""
        self.is_active = fn

    @property
    def fetch_lock(self) -> asyncio.Lock:
        if self._fetch_lock is None:
            self._fetch_lock = asyncio.Lock()
        return self._fetch_lock

    # ---- fetching / validation ----------------------------------------
    async def _get_raw(self) -> List[str]:
        now = time.monotonic()
        if self._raw and now - self._raw_ts < RAW_CACHE_TTL:
            return self._raw
        seen, out = set(), []
        for text in await _fetch_all(PROXY_SOURCES):
            for line in text.splitlines():
                toks = line.split()
                p = parse_proxy(toks[0]) if toks else None
                if p and p not in seen:
                    seen.add(p)
                    out.append(p)
        if out:
            self._raw, self._raw_ts = out, now
        return out or self._raw

    async def _validate(self, cands: List[str], want: int) -> List[str]:
        queue, alive, dead = deque(cands), [], []
        workers: List["asyncio.Task"] = []

        async def worker():
            while queue:
                p = queue.popleft()
                if await socks5_alive(p):
                    alive.append(p)
                    if len(alive) >= want:
                        me = asyncio.current_task()
                        for t in workers:
                            if t is not me:
                                t.cancel()
                        return
                else:
                    dead.append(p)

        workers.extend(asyncio.ensure_future(worker()) for _ in range(min(VALIDATE_CONCURRENCY, len(queue))))
        try:
            if workers:
                _, pending = await asyncio.wait(workers, timeout=VALIDATE_DEADLINE)
                for t in pending:
                    t.cancel()
        finally:
            for t in workers:
                t.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
        exp = time.monotonic() + BAD_TTL
        for p in dead:
            self._bad[p] = exp
        return alive

    async def fetch_alive(self, count: int) -> List[str]:
        """Return up to `count` validated proxies that are not in use / recently failed."""
        raw = await self._get_raw()
        if not raw:
            self.log_fn("[PROXY] No candidates downloaded.")
            return []
        now = time.monotonic()
        self._bad = {p: t for p, t in self._bad.items() if t > now}
        cands = [p for p in raw if p not in self.used and p not in self._bad and p not in self.spare]
        random.shuffle(cands)
        t0 = time.monotonic()
        alive = await self._validate(cands, count)
        self.log_fn(f"[PROXY] {len(alive)}/{count} alive found in {time.monotonic() - t0:.1f}s "
                    f"({len(cands)} candidates)")
        return alive

    # ---- assignment ----------------------------------------------------
    def _bind(self, uid: str, proxy: str):
        self.assignments[uid] = proxy
        self.used.add(proxy)
        self.failures.pop(uid, None)

    def _take_spare(self) -> Optional[str]:
        while self.spare:
            p = self.spare.popleft()
            if p not in self.used:
                return p
        return None

    async def assign_batch(self, uids) -> Dict[str, Optional[str]]:
        self.ensure_monitor()
        result: Dict[str, Optional[str]] = {}
        need: List[str] = []

        def sync_pass(todo):
            left = []
            for uid in todo:
                cur = self.assignments.get(uid)
                if cur:
                    result[uid] = cur
                    continue
                p = self._take_spare()
                if p:
                    self._bind(uid, p)
                    result[uid] = p
                else:
                    left.append(uid)
            return left

        need = sync_pass([str(u) for u in uids])
        if need:
            async with self.fetch_lock:                 # single-flight: one fetch serves all waiters
                need = sync_pass(need)
                if need:
                    fresh = deque(await self.fetch_alive(len(need) + SPARE_TARGET))
                    for uid in need:
                        while fresh and fresh[0] in self.used:
                            fresh.popleft()
                        if fresh:
                            p = fresh.popleft()
                            self._bind(uid, p)
                            result[uid] = p
                        else:
                            result[uid] = None
                    for p in fresh:
                        if p not in self.used and p not in self.spare:
                            self.spare.append(p)
        return result

    async def assign_one(self, uid: str) -> Optional[str]:
        return (await self.assign_batch([uid])).get(str(uid))

    def get(self, uid: str) -> Optional[str]:
        return self.assignments.get(str(uid))

    def release(self, uid: str, only_if: Optional[str] = None):
        uid = str(uid)
        p = self.assignments.get(uid)
        if p is None or (only_if is not None and p != only_if):
            return
        del self.assignments[uid]
        self.used.discard(p)
        self.failures.pop(uid, None)
        if p not in self.spare and p not in self._bad:
            self.spare.append(p)

    # ---- health monitor ------------------------------------------------
    async def health_check_all(self):
        if self.is_active is not None:
            for uid in list(self.assignments):
                try:
                    if not self.is_active(uid):
                        self.release(uid)
                except Exception:
                    pass
        snap = dict(self.assignments)
        if not snap:
            return
        sem = asyncio.Semaphore(VALIDATE_CONCURRENCY)

        async def chk(p: str) -> bool:
            async with sem:
                return await socks5_alive(p)

        results = await asyncio.gather(*(chk(p) for p in snap.values()))
        dead = []
        for (uid, proxy), ok in zip(snap.items(), results):
            if self.assignments.get(uid) != proxy:      # changed while we were probing
                continue
            if ok:
                self.failures[uid] = 0
                continue
            self.failures[uid] = self.failures.get(uid, 0) + 1
            if self.failures[uid] >= MAX_FAILURES_BEFORE_DEAD:
                dead.append((uid, proxy))
        if not dead:
            return
        for uid, proxy in dead:
            self.log_fn(f"[PROXY] Proxy {proxy} DEAD for {uid}")
            self.assignments.pop(uid, None)
            self.used.discard(proxy)
            self.failures.pop(uid, None)
            self._bad[proxy] = time.monotonic() + BAD_TTL
        fresh = await self.assign_batch([u for u, _ in dead])
        cb = self.reconnect_callback

        async def reconnect(uid: str, p: str):
            try:
                await cb(uid, p)
            except Exception as e:
                self.log_fn(f"[PROXY] Reconnect callback error for {uid}: {e}")

        jobs = []
        for uid, p in fresh.items():
            if p is None:
                self.log_fn(f"[PROXY] No replacement proxy for {uid}")
            elif cb is not None:
                self.log_fn(f"[PROXY] Reassigned {p} to {uid}")
                jobs.append(reconnect(uid, p))
        if jobs:
            await asyncio.gather(*jobs)

    async def _monitor_loop(self):
        while True:
            try:
                await asyncio.sleep(HEALTH_CHECK_INTERVAL)
                await self.health_check_all()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log_fn(f"[PROXY] Monitor error: {e}")
                await asyncio.sleep(5)

    def ensure_monitor(self):
        """Start the health monitor inside the running loop (no-op outside a loop)."""
        if self.monitor_task is not None and not self.monitor_task.done():
            return
        try:
            self.monitor_task = asyncio.get_running_loop().create_task(self._monitor_loop())
            self.log_fn("[PROXY] Health monitor started.")
        except RuntimeError:
            pass

    async def stop_monitor(self):
        t, self.monitor_task = self.monitor_task, None
        if t is not None:
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)


proxy_pool = ProxyPool()
