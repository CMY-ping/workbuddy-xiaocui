# -*- coding: utf-8 -*-
"""SessionStart 兜底钩子：只确保常驻守护在跑，不直接管理小翠本体。

- 通过 XIAOCUI_HOME 或脚本所在仓库定位 app/watch_workbuddy.py；
- 若未安装完整挂件程序则静默退出 0，不干扰会话。
"""
import ctypes
import glob
import os
import sys
from ctypes import wintypes as wt

BASE = os.environ.get("XIAOCUI_HOME") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(BASE, "app")
WATCH_PY = os.path.join(APP, "watch_workbuddy.py")
WATCH_STOP = os.path.join(APP, "watch.stop")
WATCH_MUTEX = "Local\\WorkBuddyQuotaWatch_v1"
SYNCHRONIZE = 0x00100000

k = ctypes.windll.kernel32
k.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
k.OpenMutexW.restype = wt.HANDLE
k.CloseHandle.argtypes = [wt.HANDLE]


def watcher_alive():
    h = k.OpenMutexW(SYNCHRONIZE, False, WATCH_MUTEX)
    if h:
        k.CloseHandle(h)
        return True
    return False


def pythonw():
    base = os.path.join(os.path.expanduser("~"), ".workbuddy", "binaries", "python", "versions")
    for p in sorted(glob.glob(os.path.join(base, "*", "pythonw.exe")), reverse=True):
        if os.path.isfile(p):
            return p
    return "pythonw.exe"


def main():
    try:
        if watcher_alive() or not os.path.isfile(WATCH_PY):
            return 0
        if os.path.isfile(WATCH_STOP):
            try:
                os.remove(WATCH_STOP)
            except OSError:
                pass
        ctypes.windll.shell32.ShellExecuteW(None, "open", pythonw(), '"%s"' % WATCH_PY, APP, 0)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
