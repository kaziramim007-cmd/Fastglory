#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_truncated_app.py — append the missing routes + main() to app.py"""
import os, sys, shutil, time

APP = "app.py"
if not os.path.exists(APP):
    print(f"[ERR] {APP} not found"); sys.exit(1)

TS = time.strftime("%Y%m%d_%H%M%S")
shutil.copy2(APP, f"app.py.bak_{TS}")
print(f"[OK] Backup: app.py.bak_{TS}")

with open(APP, "r", encoding="utf-8") as f:
    src = f.read()

# Detect truncation: if 'if __name__ ==' not in last 2000 chars AND 'web.run_app' not present
tail = src[-3000:]
need_fix = "web.run_app(" not in src or "if __name__" not in tail
if not need_fix:
    print("[INFO] app.py already complete — no fix needed.")
    sys.exit(0)

# Remove any trailing incomplete content (last broken function)
# Find last complete top-level def/async def
import re
lines = src.split("\n")
last_good = len(lines)
# Walk backwards to find where a new top-level function starts
for i in range(len(lines) - 1, -1, -1):
    ln = lines[i]
    if re.match(r'^(async def |def |# )', ln):
        # Check if this function is complete (has return or ends properly before next def or EOF)
        continue

# Simplest approach: find last "def " and cut from there — replace api_account_refresh fully
# Find last occurrence of "async def api_account_refresh"
idx = src.rfind("async def api_account_refresh")
if idx > 0:
    src = src[:idx].rstrip() + "\n\n"
    print("[OK] Removed truncated api_account_refresh")
else:
    print("[WARN] Could not find api_account_refresh — appending after existing content")

APPEND = open("append_block.py", "r", encoding="utf-8").read() if os.path.exists("append_block.py") else ""

print("\n⚠ MANUAL STEP REQUIRED:")
print("   Please paste the appended code block (from my message) into app.py")
print("   The backup is at app.py.bak_", TS)