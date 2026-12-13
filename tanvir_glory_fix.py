# -*- coding: utf-8 -*-
# TANVIR_GLORY_FIX  —  optional helper
# (br_engine.py wrapper already covers most of this; use if you prefer calling it directly)

import asyncio, random, time

SESSION_ROTATE_EVERY = 45
MAX_CONSEC_FAIL      = 6
RECONNECT_DELAY      = 1.5
GLORY_LOW_RATIO      = 0.15

_state_map = {}


def _get_state(uid):
    uid = str(uid)
    st = _state_map.get(uid)
    if st is None:
        st = {"consec_fail": 0, "since_rotate": 0, "total": 0}
        _state_map[uid] = st
    return st


def bump_matches(uid):
    st = _get_state(uid)
    st["since_rotate"] += 1
    st["total"] += 1
    st["consec_fail"] = 0
    return st


def assign_glory_share(base_glory, team_size, member_index):
    """Team split — semua sama, ±2% jitter (fix 3-besar-1-kecil bug)."""
    if team_size <= 0:
        return base_glory
    avg = base_glory / float(team_size)
    jitter = 1.0 + random.uniform(-0.02, 0.02)
    share = int(round(avg * jitter))
    if member_index == team_size - 1:
        prev = share * (team_size - 1)
        share = max(0, base_glory - prev)
    return share


async def _glory_is_low(bot_state, account):
    try:
        tracked = bot_state.accounts.get(str(account.get("uid")), {})
        cur = int(tracked.get("glory_available", tracked.get("glory", 0)) or 0)
        cap = int(tracked.get("glory_cap", 0) or 0)
        return cap > 0 and (cur / cap) < GLORY_LOW_RATIO
    except Exception:
        return False


async def play_one_match_safe(br_engine_mod, bot_state, account, cid, region,
                              token, group_id, on_match_complete=None,
                              global_match_index=0, **extra):
    uid = str(account.get("uid"))
    st  = _get_state(uid)

    if await _glory_is_low(bot_state, account):
        try:
            if hasattr(br_engine_mod, "re_login"):
                await br_engine_mod.re_login(bot_state, account)
        except Exception:
            pass
        st["since_rotate"] = 0

    if st["since_rotate"] >= SESSION_ROTATE_EVERY:
        try:
            if hasattr(br_engine_mod, "rotate_session"):
                await br_engine_mod.rotate_session(bot_state, account)
        except Exception:
            pass
        st["since_rotate"] = 0

    for attempt in range(1, 4):
        try:
            result = await asyncio.wait_for(
                br_engine_mod.play_game(**extra),
                timeout=1800.0,
            )
            bump_matches(uid)
            if callable(on_match_complete):
                try: on_match_complete(uid, result)
                except Exception: pass
            return result if result is not None else True
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            st["consec_fail"] += 1
        except Exception as e:
            st["consec_fail"] += 1
            try: bot_state.log(f"[{uid}] match err: {e}", "warn")
            except Exception: pass
        if st["consec_fail"] >= MAX_CONSEC_FAIL:
            try:
                if hasattr(br_engine_mod, "re_login"):
                    await br_engine_mod.re_login(bot_state, account)
            except Exception:
                pass
            st["consec_fail"] = 0
            await asyncio.sleep(2.0)
        if attempt >= 3:
            return False
        await asyncio.sleep(RECONNECT_DELAY)
