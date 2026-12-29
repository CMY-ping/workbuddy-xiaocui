# -*- coding: utf-8 -*-
"""可移植常驻守护：按「卡片总开关 + WorkBuddy 进程 + manual_stop.flag」调度小翠本体。

- XIAOCUI_HOME：完整小翠程序根目录（默认本仓库根目录）
- XIAOCUI_PLUGIN_KEY：settings.json enabledPlugins 总开关键
- XIAOCUI_DAILY_HOOK：可选的用户自配每日 Python 脚本（默认空，不执行任何命令）
- 心跳契约：挂件每 10 秒原子写 app/widget_heartbeat.json {"ts":..., "pid":...}；
  守护在心跳超 300 秒时判定「窗口在但后台任务僵死」并先杀后拉。未写心跳的旧版挂件不受影响。
- 守护自身不随「关闭小翠」退出；watch.stop 仅用于卸载自启。
"""
import ctypes
import glob
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes as wt

BASE = os.environ.get("XIAOCUI_HOME") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(BASE, "app")
SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".workbuddy", "settings.json")
PLUGIN_KEY = os.environ.get("XIAOCUI_PLUGIN_KEY", "workbuddy-xiaocui@xiaocui-local")
DAILY_HOOK = os.environ.get("XIAOCUI_DAILY_HOOK", "")
LOG = os.path.join(APP, "watch.log")
STOP = os.path.join(APP, "watch.stop")
MANUAL_OFF = os.path.join(APP, "manual_stop.flag")
PID_FILE = os.path.join(APP, "widget.pid")
HEARTBEAT_FILE = os.path.join(APP, "widget_heartbeat.json")
DAILY_HOOK_STATE = os.path.join(APP, "daily_hook_state.json")
DAILY_HOOK_LOG = os.path.join(APP, "daily_hook.log")
WIDGET = os.path.join(APP, "quota_widget.py")
INTERVAL = 3.0
LAUNCH_COOLDOWN = 12.0
HEARTBEAT_TIMEOUT = 300.0
DAILY_HOOK_RETRY = 300.0
DAILY_HOOK_TIMEOUT = 90.0

k = ctypes.windll.kernel32
u = ctypes.windll.user32

ERROR_ALREADY_EXISTS = 183
TH32CS_SNAPPROCESS = 0x00000002
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
CREATE_NO_WINDOW = 0x08000000


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


k.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k.CreateToolhelp32Snapshot.restype = wt.HANDLE
k.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k.Process32FirstW.restype = wt.BOOL
k.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k.Process32NextW.restype = wt.BOOL
k.CloseHandle.argtypes = [wt.HANDLE]
k.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
k.CreateMutexW.restype = wt.HANDLE
k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k.OpenProcess.restype = wt.HANDLE
k.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
k.TerminateProcess.restype = wt.BOOL
u.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
u.FindWindowW.restype = wt.HWND
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
u.GetWindowThreadProcessId.restype = wt.DWORD


def log(msg):
    try:
        os.makedirs(APP, exist_ok=True)
        if os.path.isfile(LOG) and os.path.getsize(LOG) > 65536:
            os.remove(LOG)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%m-%d %H:%M:%S"), msg))
    except OSError:
        pass


def decide_action(enabled, manual_off, wb_running, widget_running, since_last_launch, heartbeat_age=None):
    """纯决策函数（便于性质测试）：返回 'launch' / 'restart' / 'stop' / 'none'。

    heartbeat_age 为 None 表示挂件未写心跳（旧版或刚启动），不触发僵死重启；
    每次拉起/停止都会清理旧心跳文件，因此无需对年龄取 min，避免掩盖启动初期的僵死。
    """
    if not enabled or manual_off or not wb_running:
        return "stop" if widget_running else "none"
    if widget_running:
        if heartbeat_age is not None and heartbeat_age > HEARTBEAT_TIMEOUT and since_last_launch >= LAUNCH_COOLDOWN:
            return "restart"
        return "none"
    if since_last_launch >= LAUNCH_COOLDOWN:
        return "launch"
    return "none"


def read_card_enabled():
    """读取失败返回 None，本轮跳过，绝不误杀。"""
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return bool((data.get("enabledPlugins") or {}).get(PLUGIN_KEY, False))
    except Exception:
        return None


def workbuddy_running():
    snap = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == wt.HANDLE(-1).value:
        return False
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == "workbuddy-app.exe":
                return True
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return False


def xiaocui_window():
    return u.FindWindowW("WBQuotaXiaoCui", None)


def heartbeat_age(now):
    """返回挂件心跳距今秒数；文件缺失或损坏返回 None（兼容旧版挂件）。"""
    try:
        with open(HEARTBEAT_FILE, "r", encoding="utf-8") as f:
            ts = float(json.load(f).get("ts", 0))
        return max(0.0, now - ts) if ts > 0 else None
    except Exception:
        return None


def pythonw():
    base = os.path.join(os.path.expanduser("~"), ".workbuddy", "binaries", "python", "versions")
    for p in sorted(glob.glob(os.path.join(base, "*", "pythonw.exe")), reverse=True):
        if os.path.isfile(p):
            return p
    return "pythonw.exe"


def python_cli():
    """与 pythonw 同目录的控制台解释器，用于可选每日钩子捕获输出。"""
    pyw = pythonw()
    if pyw != "pythonw.exe":
        cand = os.path.join(os.path.dirname(pyw), "python.exe")
        if os.path.isfile(cand):
            return cand
    return sys.executable


def save_daily_hook_state(state):
    try:
        os.makedirs(APP, exist_ok=True)
        tmp = DAILY_HOOK_STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, DAILY_HOOK_STATE)
    except OSError:
        pass


def read_daily_hook_state():
    try:
        with open(DAILY_HOOK_STATE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def daily_hook_due(now):
    """按本地日期去重；失败后 DAILY_HOOK_RETRY 秒内不重复执行。"""
    if not DAILY_HOOK:
        return False
    st = read_daily_hook_state()
    if st.get("date") == time.strftime("%Y-%m-%d", time.localtime(now)):
        return False
    if st.get("rc") not in (0, None) and now - float(st.get("ts") or 0) < DAILY_HOOK_RETRY:
        return False
    return os.path.isfile(DAILY_HOOK) and DAILY_HOOK.lower().endswith(".py")


def run_daily_hook_if_due(now):
    """可选每日任务钩子：与挂件可见性解耦，卡片 ON 且 WorkBuddy 运行时按日触发一次。

    默认 DAILY_HOOK 为空，不执行任何外部命令；脚本完全由使用者显式指定。
    """
    if not daily_hook_due(now):
        return False
    log("daily hook due -> %s" % DAILY_HOOK)
    rc = -1
    try:
        cp = subprocess.run(
            [python_cli(), DAILY_HOOK], cwd=APP,
            capture_output=True, text=True, timeout=DAILY_HOOK_TIMEOUT,
            creationflags=CREATE_NO_WINDOW,
        )
        rc = cp.returncode
        out = ((cp.stdout or "") + (cp.stderr or "")).strip()[-1500:]
        if out:
            with open(DAILY_HOOK_LOG, "w", encoding="utf-8") as f:
                f.write(out + "\n")
    except Exception as e:
        log("daily hook failed: %s" % e)
    save_daily_hook_state({"date": time.strftime("%Y-%m-%d", time.localtime(now)), "ts": now, "rc": rc})
    log("daily hook done rc=%s" % rc)
    return True


def stop_xiaocui():
    hwnd = xiaocui_window()
    pid = 0
    if hwnd:
        pid_ref = wt.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_ref))
        pid = pid_ref.value
    if not pid:
        try:
            with open(PID_FILE, "r", encoding="utf-8") as f:
                pid = int(f.read().strip())
        except Exception:
            pid = 0
    if pid:
        h = k.OpenProcess(0x0001, False, pid)
        if h:
            k.TerminateProcess(h, 0)
            k.CloseHandle(h)
            log("widget stopped (pid=%s)" % pid)
    for p in (PID_FILE, HEARTBEAT_FILE):
        try:
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass


def launch_xiaocui():
    try:
        if os.path.isfile(HEARTBEAT_FILE):
            os.remove(HEARTBEAT_FILE)
    except OSError:
        pass
    if not os.path.isfile(WIDGET):
        log("widget script missing: %s" % WIDGET)
        return
    pyw = pythonw()
    try:
        hinst = ctypes.windll.shell32.ShellExecuteW(None, "open", pyw, '"%s"' % WIDGET, APP, 0)
        if hinst > 32:
            log("widget launched via ShellExecute")
            return
        log("ShellExecute rc=%s, fallback to Popen" % hinst)
    except Exception as e:
        log("ShellExecute failed: %s" % e)
    flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    cmd = [pyw, WIDGET]
    try:
        p = subprocess.Popen(cmd, cwd=APP, creationflags=flags | CREATE_BREAKAWAY_FROM_JOB,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True)
    except OSError as e1:
        try:
            p = subprocess.Popen(cmd, cwd=APP, creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True)
        except OSError as e2:
            log("launch failed: %s / %s" % (e1, e2))
            return
    log("widget launched pid=%s" % p.pid)


def main():
    mutex = k.CreateMutexW(None, False, "Local\\WorkBuddyQuotaWatch_v1")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        return
    log("watcher started (portable v3, home=%s, daily_hook=%s)" % (BASE, bool(DAILY_HOOK)))
    last_launch = 0.0
    prev_enabled = read_card_enabled()
    while True:
        if os.path.isfile(STOP):
            try:
                os.remove(STOP)
            except OSError:
                pass
            log("watch.stop found -> watcher exit")
            return
        enabled = read_card_enabled()
        if enabled is None:
            time.sleep(INTERVAL)
            continue
        if prev_enabled is False and enabled is True and os.path.isfile(MANUAL_OFF):
            try:
                os.remove(MANUAL_OFF)
                log("manual_stop.flag cleared (card OFF->ON)")
            except OSError:
                pass
        prev_enabled = enabled
        manual_off = os.path.isfile(MANUAL_OFF)
        wb_up = workbuddy_running()
        widget_up = bool(xiaocui_window())
        now = time.time()
        hb_age = heartbeat_age(now)
        action = decide_action(enabled, manual_off, wb_up, widget_up, now - last_launch, hb_age)
        if action == "stop":
            log("stop condition met (enabled=%s manual_off=%s wb=%s)" % (enabled, manual_off, wb_up))
            stop_xiaocui()
            time.sleep(1.0)
        elif action == "restart":
            log("widget heartbeat stale (age=%ss) -> restart" % int(hb_age or 0))
            stop_xiaocui()
            time.sleep(1.0)
            last_launch = time.time()
            launch_xiaocui()
            time.sleep(2.0)
        elif action == "launch":
            last_launch = time.time()
            log("launching widget (enabled=True wb=True)")
            launch_xiaocui()
            time.sleep(2.0)
        # 每日任务与挂件可见性解耦：后台常开、窗口隐藏时仍按日触发
        if enabled and not manual_off and wb_up:
            run_daily_hook_if_due(now)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
