---
name: xiaocui
description: 开启小翠、启动小翠、关闭小翠、小翠状态、小翠怎么没出来、看板娘没显示、额度球不出现时使用。通过本技能管理 Windows 上的 WorkBuddy 桌面常驻额度看板娘「小翠」，查询运行状态/PID/面板就绪情况，并说明卡片总开关与常驻守护的关系。
---

# 小翠额度看板娘（社区技能）

小翠是依附于 WorkBuddy 主窗口的桌面常驻看板娘：WorkBuddy 开着且插件卡片总开关开启时，小翠一直驻留在主窗内，左键点击即可弹出额度面板。
本仓库为**轻量技能/管理包**：提供 `SKILL.md`、跨机器可移植的启停管理脚本、插件图标（翡翠绿猫耳 + 6 格电量）与 v9 成品精灵帧（8 张）。**不包含**客户端私有积分接口调用、自动签到、注册表写入或本机路径硬编码。

## 何时使用

- 「开启小翠」「启动小翠」「把小翠叫出来」
- 「关闭小翠」「把小翠收起来」
- 「小翠状态」「小翠在跑吗」「小翠怎么没出来」「看板娘没了」
- 询问小翠为什么没有自启动、卡片开关与挂件的关系

## 执行方式

始终通过本技能目录下的脚本执行，不要直接杀进程：

```bash
python "<skill目录>/scripts/control.py" status
python "<skill目录>/scripts/control.py" start
python "<skill目录>/scripts/control.py" stop
```

**路径配置**（无需改代码）：

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `XIAOCUI_HOME` | 本仓库根目录 | 完整小翠程序所在目录（其下需有 `app/quota_widget.py`、`app/watch_workbuddy.py` 与根目录 `.cmd` 入口） |
| `XIAOCUI_PLUGIN_KEY` | `workbuddy-xiaocui@xiaocui-local` | WorkBuddy `settings.json` 中作为总开关的 `enabledPlugins` 键 |
| `XIAOCUI_DAILY_HOOK` | 空（不执行） | 可选的用户自配每日 `.py` 脚本；按本地日期每天触发一次，与挂件可见性无关 |

若只安装了本轻量包而没有完整挂件程序，`status` 仍可运行；`start`/`stop` 会提示缺少 `app/quota_widget.py` 及设置方式。

## 控制模型（回答用户时准确转述）

1. **卡片开关 = 总开关**：`%USERPROFILE%\.workbuddy\settings.json` 的 `enabledPlugins[XIAOCUI_PLUGIN_KEY]` 为 `true` 且 `WorkBuddy-app.exe` 运行时，守护约每 3 秒检查一次，小翠窗口缺失即补拉；拨到 `false` 后约 3 秒收起挂件。
2. **守护常驻不退出**：关闭小翠只停挂件本体并写 `app/manual_stop.flag` 防止立即补拉，守护进程继续待命；卡片开关 `false → true` 跳变时自动清除该标记。仅卸载自启时使用的 `watch.stop` 会让守护退出。
3. **`start` 不直接派生挂件**：只打开卡片总开关、清标记并确保守护在跑，随后由沙箱外守护拉起挂件，避免会话沙箱作业污染子进程（退出码 5）。守护拉不起来时直接报错退出，不退回本地派生。
4. **跟随 WorkBuddy 窗口**：主窗最小化/隐藏时挂件按自身 owned-window 逻辑隐藏并自动跟随；卡片开启状态下 WorkBuddy 重启后小翠自动回来，无需新建任务发消息。
5. **心跳防僵死**：挂件每 10 秒原子写 `app/widget_heartbeat.json`；守护在心跳超 300 秒且过启动冷却时先杀后拉，修复「窗口在但后台任务停摆」；不写心跳的旧版挂件不受影响。
6. **每日任务不受可见性门控**：守护在卡片 ON 且 WorkBuddy 运行时按本地日期触发 `XIAOCUI_DAILY_HOOK`（默认空，由用户显式配置），挂件隐藏时同样执行；结果按日期去重写入 `app/daily_hook_state.json`。回答「为什么今天没自动领取」时，应同时检查挂件隐藏态领取逻辑与每日钩子配置。

## 结果处理

1. 如实转述 `status` 输出的挂载根目录、卡片总开关、守护、手动停用标记、挂件 PID、角色窗口与主 UI 窗口、面板位图状态。
2. 卡片开启但小翠未出现：先检查 `XIAOCUI_HOME` 是否指向完整程序、守护是否在跑、`manual_stop.flag` 是否存在，再看 `app/watch.log` 与 `app/widget.log`。
3. `start` 超时：确认 WorkBuddy 主程序正在运行，且挂件程序未被会话沙箱隔离。

## 边界

- 仅支持 Windows + WorkBuddy 5.13.2 本地插件/技能机制；非腾讯官方出品或认证。
- 不调用 WorkBuddy 私有积分桥、不内置自动签到、不读写用户积分数据、不修改注册表开机自启项；`XIAOCUI_DAILY_HOOK` 仅执行使用者显式提供的脚本。
- 不修改 WorkBuddy 安装目录；角色成品帧与图标仅供个人使用，v9 角色形象为作者自绘。
