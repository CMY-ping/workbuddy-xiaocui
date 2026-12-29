# -*- coding: utf-8 -*-
"""小翠启停与状态查询：python control.py start|stop|status

完全可移植：不含个人路径或固定 Python 版本。
- XIAOCUI_HOME：完整小翠程序根目录（默认本仓库根目录，需其下有 app/quota_widget.py）
- XIAOCUI_PLUGIN_KEY：WorkBuddy settings.json 中作为总开关的 enabledPlugins 键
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
START_CMD = "启动小翠.cmd"
STOP_CMD = "停止小翠.cmd"
PID_FILE = os.path.join(APP, "widget.pid")
HEARTBEAT_FILE = os.path.join(APP, "widget_heartbeat.json")
HEARTBEAT_TIMEOUT = 300.0
DAILY_HOOK_STATE = os.path.join(APP, "daily_hook_state.json")
DAILY_HOOK = os.environ.get("XIAOCUI_DAILY_HOOK", "")
WATCH_STOP = os.path.join(APP, "watch.stop")
MANUAL_OFF = os.path.join(APP, "manual_stop.flag")
WATCH_PY = os.path.join(APP, "watch_workbuddy.py")
WIDGET_PY = os.path.join(APP, "quota_widget.py")
PANEL_META = os.path.join(APP, "_runtime", "panel", "panel.json")
PANEL_BIN = os.path.join(APP, "_runtime", "panel", "panel.bin")
LOG_FILE = os.path.join(BASE, "evidence", "logs", "plugin_ensure.log")
SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".workbuddy", "settings.json")
PLUGIN_KEY = os.environ.get("XIAOCUI_PLUGIN_KEY", "workbuddy-xiaocui@xiaocui-local")
MUTEX_NAME = "Local\\WorkBuddyQuotaXiaoCui_v1"
WATCH_MUTEX = "Local\\WorkBuddyQuotaWatch_v1"
WATCH_MUTEX_NAME = wt.LPCWSTR
STILL_ACTIVE = 259
CREATE_NO_WINDOW = 0x08000000
SYNCHRONIZE = 0x00100000

k = ctypes.windll.kernel32
u = ctypes.windll.user32
k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k.OpenProcess.restype = wt.HANDLE
k.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
k.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
k.CloseHandle.argtypes = [wt.HANDLE]
k.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, WATCH_MUTEX_NAME]
k.OpenMutexW.restype = wt.HANDLE
u.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
u.FindWindowW.restype = wt.HWND
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
u.IsWindowVisible.argtypes = [wt.HWND]
u.IsWindowVisible.restype = wt.BOOL


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("[%s] control: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def pythonw():
    base = os.path.join(os.path.expanduser("~"), ".workbuddy", "binaries", "python", "versions")
    for p in sorted(glob.glob(os.path.join(base, "*", "pythonw.exe")), reverse=True):
        if os.path.isfile(p):
            return p
    return "pythonw.exe"


def pid_alive(pid):
    h = k.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wt.DWORD()
        if not k.GetExitCodeProcess(h, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def current_pid():
    hwnd = u.FindWindowW("WBQuotaXiaoCui", None)
    if hwnd:
        pid_ref = wt.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_ref))
        if pid_ref.value and pid_alive(pid_ref.value):
            return pid_ref.value
    try:
        with open(PID_FILE, "r", encoding="utf-8") as f:
            pid = int(f.read().strip())
        if pid_alive(pid):
            return pid
    except Exception:
        pass
    return None


def mutex_exists(name=MUTEX_NAME):
    h = k.OpenMutexW(SYNCHRONIZE, False, name)
    if h:
        k.CloseHandle(h)
        return True
    return False


def panel_ready():
    return os.path.isfile(PANEL_META) and os.path.isfile(PANEL_BIN)


def card_enabled():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return bool((json.load(f).get("enabledPlugins") or {}).get(PLUGIN_KEY, False))
    except Exception:
        return None


def set_card_enabled(value):
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        ep = data.setdefault("enabledPlugins", {})
        if ep.get(PLUGIN_KEY) is value:
            return True
        ep[PLUGIN_KEY] = value
        tmp = SETTINGS_FILE + ".xiaocui.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_FILE)
        return True
    except Exception as e:
        log("set_card_enabled(%s) failed: %s" % (value, e))
        return False


def status():
    pid = current_pid()
    alive = pid is not None
    cat = u.FindWindowW("WBQuotaXiaoCui", None)
    panel = u.FindWindowW("WBQuotaXiaoCuiPanel", None)
    ce = card_enabled()
    print("程序根目录：%s" % BASE)
    print("卡片总开关（%s）：%s" % (PLUGIN_KEY, "开启" if ce else ("关闭" if ce is False else "未知")))
    print("守护进程：%s" % ("在跑" if mutex_exists(WATCH_MUTEX) else "未运行"))
    print("手动停用标记：%s" % ("存在" if os.path.isfile(MANUAL_OFF) else "无"))
    print("挂件运行状态：%s" % ("运行中" if alive else "未运行"))
    print("PID：%s" % (pid if alive else "-"))
    print("角色窗口：%s" % ("已创建" if cat else "无"))
    print("主 UI 窗口：%s（当前%s）" % ("已创建" if panel else "无",
                                       "可见" if panel and u.IsWindowVisible(panel) else "隐藏"))
    print("面板位图：%s" % ("已就绪" if panel_ready() else "未就绪"))
    hb = "无（旧版挂件或未启动）"
    try:
        with open(HEARTBEAT_FILE, "r", encoding="utf-8") as f:
            age = max(0.0, time.time() - float(json.load(f).get("ts", 0)))
        hb = "%.1f 秒前（%s）" % (age, "正常" if age <= HEARTBEAT_TIMEOUT else "超时")
    except Exception:
        pass
    print("业务心跳：%s" % hb)
    dh = "未配置"
    try:
        with open(DAILY_HOOK_STATE, "r", encoding="utf-8") as f:
            st = json.load(f)
        dh = "%s 执行 rc=%s" % (st.get("date") or "?", st.get("rc"))
    except Exception:
        pass
    if DAILY_HOOK:
        print("每日任务钩子：%s（状态：%s）" % (DAILY_HOOK, dh))
    return 0 if alive else 1


def clean_env():
    env = os.environ.copy()
    for key in list(env):
        ku = key.upper()
        v = env.get(key, "")
        if ku.startswith("LSBOX_") or ku.startswith("SANDBOX_") or ku.startswith("CODEBUDDY_SANDBOX"):
            env.pop(key, None)
        elif key in ("BASH_ENV", "NODE_OPTIONS", "PYTHONPATH") and ("sandbox-center" in v.lower() or key == "BASH_ENV"):
            env.pop(key, None)
    return env


def ensure_watcher():
    if mutex_exists(WATCH_MUTEX):
        return True
    if not os.path.isfile(WATCH_PY):
        return False
    for p in (WATCH_STOP, MANUAL_OFF):
        try:
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass
    pyw = pythonw()
    try:
        import comtypes.client
        xml = (
            '<?xml version="1.0" encoding="UTF-16"?>'
            '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
            '<Triggers /><Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType>'
            '<RunLevel>LeastPrivilege</RunLevel></Principal></Principals>'
            '<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>'
            '<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>'
            '<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>'
            '<ExecutionTimeLimit>PT0S</ExecutionTimeLimit><Hidden>true</Hidden>'
            '</Settings><Actions Context="Author"><Exec><Command>%s</Command>'
            '<Arguments>"%s"</Arguments><WorkingDirectory>%s</WorkingDirectory>'
            '</Exec></Actions></Task>'
        ) % (pyw, WATCH_PY, APP)
        svc = comtypes.client.CreateObject("Schedule.Service")
        svc.Connect()
        folder = svc.GetFolder("\\")
        name = "XiaoCuiEnsureWatchTmp"
        folder.RegisterTask(name, xml, 6, None, None, 3, None)
        folder.GetTask(name).Run(None)
        time.sleep(1.5)
        try:
            folder.DeleteTask(name, 0)
        except Exception:
            pass
        for _ in range(20):
            if mutex_exists(WATCH_MUTEX):
                return True
            time.sleep(0.25)
    except Exception as e:
        log("COM ensure_watcher fallback: %s" % e)
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "open", pyw, '"%s"' % WATCH_PY, APP, 0)
        return rc > 32
    except Exception as e:
        log("ensure_watcher failed: %s" % e)
        return False


def missing_app_hint():
    print("未找到完整小翠程序：%s" % WIDGET_PY)
    print("本仓库为轻量技能/管理包。请安装完整挂件程序，或设置环境变量 XIAOCUI_HOME 指向其根目录。")


def start():
    if not os.path.isfile(WIDGET_PY) or not os.path.isfile(os.path.join(BASE, START_CMD)):
        missing_app_hint()
        return 1
    set_card_enabled(True)
    for p in (MANUAL_OFF, WATCH_STOP):
        try:
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass
    watcher_ok = ensure_watcher()
    if not watcher_ok:
        print("无法拉起常驻守护；为避免会话沙箱污染子进程，本脚本不会直接派生挂件。")
        log("start failed: watcher unavailable")
        return 1
    pid = current_pid()
    if not pid:
        for _ in range(100):
            pid = current_pid()
            if pid:
                break
            time.sleep(0.2)
    if pid:
        print("已开启（卡片总开关已打开），PID %s。守护在跑，WorkBuddy 开着即自动驻留。" % pid)
        log("start ok pid=%s" % pid)
        return 0
    print("启动超时：20 秒内未发现挂件窗口/进程，请检查 app\\watch.log、app\\widget.log 与 WorkBuddy 是否在运行。")
    log("start timeout")
    return 1


def stop():
    set_card_enabled(False)
    if os.path.isfile(os.path.join(BASE, STOP_CMD)):
        subprocess.run(["cmd.exe", "/c", STOP_CMD], cwd=BASE, env=clean_env(),
                       creationflags=CREATE_NO_WINDOW, timeout=25,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        pid = current_pid()
        if pid:
            h = k.OpenProcess(0x0001, False, pid)
            if h:
                k.TerminateProcess(h, 0)
                k.CloseHandle(h)
        for p in (PID_FILE, HEARTBEAT_FILE):
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass
    time.sleep(1.2)
    if current_pid():
        print("停止失败，挂件进程仍在运行。")
        return 1
    print("已停止小翠（卡片总开关已关闭）；守护保留待命，重新打开卡片或执行 start 即可恢复。")
    log("stop ok")
    return 0


def main():
    cmd = sys.argv[1].lower() if len(sys.argv) > 1 else "status"
    if cmd == "start":
        return start()
    if cmd == "stop":
        return stop()
    if cmd == "status":
        return status()
    print("用法：control.py start|stop|status")
    return 2


if __name__ == "__main__":
    sys.exit(main())
