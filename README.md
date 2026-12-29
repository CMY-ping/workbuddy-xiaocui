# workbuddy-xiaocui

WorkBuddy 桌面常驻额度看板娘「小翠」的 Agent Skill / 轻量管理包。

An Agent Skill and portable management kit for the XiaoCui desktop quota mascot on WorkBuddy (Windows).

> 独立社区作品，非腾讯官方出品、认证或授权。本仓库不含 WorkBuddy 私有积分接口调用、自动签到或个人数据。

## 它做什么

小翠是挂在 WorkBuddy 主窗口内的看板娘：WorkBuddy 开着且插件卡片总开关开启时，小翠一直在，左键点击弹出额度面板。本仓库提供：

1. `SKILL.md`：让 Agent 识别「开启/关闭/查询小翠」等意图，并准确解释卡片总开关与常驻守护的关系。
2. `scripts/`：可移植的 `control.py`（start / stop / status）、`watch_workbuddy.py`（常驻调度守护）与 `ensure_watcher.py`（SessionStart 兜底钩子）。
3. `ai.workbuddy/assets/icon.svg|png`：插件图标（翡翠绿猫耳 + 6 格电量；WorkBuddy 客户端固定回退读取该路径）。
4. `assets/frames/`：v9 定稿 8 张成品精灵帧（开心 / 平静 / 疲惫 / 睡着 / 惊喜 / 疑惑 / 认真 / 挥手）。

**本仓库是轻量包，不是完整挂件程序本体**：要实际显示小翠，需要本机已安装完整挂件（`app/quota_widget.py`、`app/render.py` 等）并通过环境变量指给脚本。

## 安装到你的 Agent

仓库根目录就是 skill 目录（含顶层 `SKILL.md`）：

```bash
git clone https://github.com/CMY-ping/workbuddy-xiaocui.git
# 把 workbuddy-xiaocui 整个文件夹放进 Agent 的 skills 目录
```

需要 WorkBuddy 客户端时，也可将 `.codebuddy-plugin/` + `ai.workbuddy/` 作为本地插件源安装（插件名 `workbuddy-xiaocui`，`plugin.json` 不含个人路径）。

## 配置

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `XIAOCUI_HOME` | 仓库根目录 | 完整小翠程序根目录；需其下有 `app/quota_widget.py`、`app/watch_workbuddy.py` 及根目录 `启动小翠.cmd` / `停止小翠.cmd` |
| `XIAOCUI_PLUGIN_KEY` | `workbuddy-xiaocui@xiaocui-local` | `%USERPROFILE%\.workbuddy\settings.json` 中 `enabledPlugins` 的总开关键 |
| `XIAOCUI_DAILY_HOOK` | 空（不执行） | 可选的用户自配每日 Python 脚本路径；卡片 ON 且 WorkBuddy 运行时每天按日触发一次，与挂件窗口是否可见无关 |

插件总开关读取与写入都只针对上述单个键，原子替换，不影响其他配置。本仓库**不含**任何自动签到或私有积分接口脚本；每日钩子完全由使用者自行提供，默认关闭。

## 手动使用

```bash
python "<skill目录>/scripts/control.py" status
python "<skill目录>/scripts/control.py" start
python "<skill目录>/scripts/control.py" stop
```

| 命令 | 行为 |
| --- | --- |
| `status` | 输出挂载根目录、卡片总开关、守护进程、手动停用标记、挂件 PID、角色/主 UI 窗口、面板位图、业务心跳与每日钩子状态 |
| `start` | 打开卡片总开关、清除 `manual_stop.flag` / `watch.stop`，确保守护在跑（缺失时通过计划任务 COM 在会话沙箱外拉起），随后由守护拉起挂件；**绝不从调用方进程直接派生挂件** |
| `stop` | 关闭卡片总开关、写 `manual_stop.flag` 并停止挂件本体；**守护保留待命** |

## 控制模型

| 条件 | 小翠挂件 | 守护进程 |
| --- | --- | --- |
| 卡片 ON + `WorkBuddy-app.exe` 运行 | 窗口缺失时 ≤3 秒补拉 | 常驻 |
| 卡片 OFF | ≤3 秒收起，不补拉 | 常驻 |
| 手动 `stop` | 收起并写 `manual_stop.flag` | 常驻（卡片 OFF→ON 或 `start` 自动清标记恢复） |
| WorkBuddy 退出 | 挂件按 owned-window 逻辑隐藏 | 常驻，WorkBuddy 重开后自动恢复 |
| 窗口仍在但后台任务僵死 | 心跳超过 300 秒时先杀后拉新实例 | 常驻；旧版挂件不写心跳则不受影响 |
| 每日任务（可选钩子） | 与窗口可见性完全解耦 | 仅在卡片 ON、WorkBuddy 运行时按本地日期触发一次，失败 5 分钟后重试 |

### 心跳契约（防「窗口在但任务停摆」）

完整挂件每 10 秒原子写入 `app/widget_heartbeat.json`：

```json
{"ts": 1767000000.0, "pid": 12345}
```

守护读取 `ts` 计算距今秒数，超过 `HEARTBEAT_TIMEOUT = 300` 秒且已过 12 秒启动冷却即执行 `restart`（先杀旧进程再拉起），并在每次拉起/停止时清理旧心跳文件，避免刚启动误杀。未写心跳的旧版挂件返回 `None`，不触发重启，保持向后兼容。

### 每日任务与可见性解耦

WorkBuddy 主窗最小化或被遮挡时，挂件会按 owned-window 逻辑隐藏；若每日任务仍绑在「可见态」上，就会出现「电脑一直开机却整日未执行」的问题。本包用两层机制规避：

1. 完整挂件本体（本机常驻版）已把每日领取移出 `active_evt` 可见性门控，隐藏态仍每 5 分钟检查一次；
2. 本管理包额外提供 `XIAOCUI_DAILY_HOOK`：指定一个你自己的 `.py` 脚本，守护在卡片 ON 且 WorkBuddy 运行时按日触发一次，与挂件可见/隐藏无关；执行结果记入 `app/daily_hook_state.json`，输出末尾写入 `app/daily_hook.log`。默认不配置、不执行任何命令。

`watch_workbuddy.py` 的决策函数是纯函数 `decide_action(enabled, manual_off, wb_running, widget_running, since_last_launch, heartbeat_age=None)`，覆盖 96 种布尔/冷却/心跳组合性质测试：仅当「卡片 ON、无手动停用、WorkBuddy 运行、挂件缺失、超过 12 秒冷却」时启动；心跳超 300 秒时重启；任一关闭条件成立时若挂件在则停止。

## 插件钩子说明（WorkBuddy 5.13.2）

`ensure_watcher.py` 只确保常驻守护互斥锁 `Local\WorkBuddyQuotaWatch_v1` 存在，不直接管理挂件本体。若要在客户端配置 SessionStart 钩子，请将命令写为**绝对路径**：

```json
{
  "hooks": {
    "SessionStart": [{ "hooks": [{ "type": "command", "command": "\"<python.exe 绝对路径>\" \"<本仓库>/scripts/ensure_watcher.py\"", "timeout": 15 }] }]
  }
}
```

该版本客户端的 hook shell 不会展开 `${CODEBUDDY_PLUGIN_ROOT}`，因此仓库不附带写死路径的 `hooks.json`。

## 目录结构

```
workbuddy-xiaocui/
├── SKILL.md                       # Agent 技能定义
├── README.md
├── LICENSE                        # MIT
├── .gitignore
├── .codebuddy-plugin/plugin.json  # WorkBuddy 插件清单（无个人路径、无 icon 字段）
├── ai.workbuddy/assets/           # 插件图标固定回退路径
│   ├── icon.svg
│   └── icon.png
├── assets/frames/                 # v9 定稿 8 张成品精灵帧
└── scripts/
    ├── control.py
    ├── watch_workbuddy.py
    └── ensure_watcher.py
```

## 前置条件与限制

- Windows 10/11 + WorkBuddy 桌面客户端（测试于 5.13.2）；Python 3.10+（脚本仅用标准库，仅 `control.py` 在拉起守护时可选使用 `comtypes`）。
- 守护与挂件需运行在会话沙箱之外；从受限终端直接派生会导致子进程退出码 5（面板合成/积分刷新失败）。`control.py start` 通过沙箱外守护规避此问题。
- 仅包含 8 张 v9 成品帧与图标；过程稿、评审图与第三方参考素材不包含在本仓库。
- 自动登录自启（HKCU Run）需由使用者自行配置，本技能不修改注册表。

## License

[MIT](LICENSE)
