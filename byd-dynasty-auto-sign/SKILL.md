---
name: byd-dynasty-auto-sign
description: 在 WorkBuddy 中一键部署「比亚迪王朝网（BYD 王朝小程序）每日自动签到」：部署本地 YYB Go 微信取码服务、扫码绑定微信账号、生成并试跑签到脚本、配置开机自启与 WorkBuddy 每日定时任务。当用户提到「比亚迪签到」「王朝签到」「BYD 自动签到」「byd_sign」「每日签到任务」或希望定时完成比亚迪 App 签到时使用本技能。
agent_created: true
---

# 比亚迪王朝网每日自动签到

把「微信小程序取 code → 换 session → 王朝签到接口」整条链路落地为本地脚本 + WorkBuddy 定时任务。适用于 Windows（macOS/Linux 思路相同，取码服务改用对应二进制或 Docker）。

## 总体架构

```
WorkBuddy 定时任务（每天 HH:MM）
   └─ python byd_sign.py
         ├─ POST http://127.0.0.1:8000/wxapp/getCode   （本地 YYB Go 取码服务 → 微信 code）
         ├─ POST weixin90.bydauto.com.cn  mina.decryptCode （AES 加密 → session_id）
         └─ POST common-mina-gateway.bydauto.com/dynasty .../sign/signIn （签到）
```

- 只支持 **王朝网** 小程序（AppID `wxa28c31d4ff7ae869`）。海洋网/比亚迪 App 其他入口可能返回 `50010`，不要混用。
- 取码服务必须是**独立常驻进程**，不能依赖 WorkBuddy 的后台 shell（会话结束会被回收）。用 Windows 计划任务 / 启动文件夹启动。
- 全程不要向用户输出微信 `code`、`session_id`、管理员密码、`.env` 密钥等内容。

## 前置确认（开始前问清）

1. 运行方式：默认用户本机 Windows 电脑，需要一台**长期开机**的机器。
2. 微信：准备一个**已绑定比亚迪王朝小程序/App** 的微信，用于给 YYB Go 扫码；手机号无需再走短信绑定。
3. 每日执行时间（默认 `08:00`，可改）。
4. 是否同意在本机运行第三方取码服务 YYB Go Enhanced（开源，本地 `127.0.0.1:8000`）。

## 执行流程

### Step 1. 准备工作区与依赖

在用户工作区创建 `<WORKSPACE>/byd-sign/`，复制本技能自带脚本与配置模板：

```bash
mkdir -p "<WORKSPACE>/byd-sign"
cp "<SKILL_DIR>/scripts/byd_sign.py" "<WORKSPACE>/byd-sign/byd_sign.py"
cp "<SKILL_DIR>/assets/config.template.json" "<WORKSPACE>/byd-sign/config.json"
python -m pip install requests pycryptodome
python -c "import requests, Crypto; print('deps ok')"
```

`byd_sign.py` 只依赖上述两个包，支持环境变量/代理绕过（内部 `requests` 已禁用系统代理）。

### Step 2. 部署并常驻启动 YYB Go 取码服务

1. 从 `https://github.com/525815266/YYB-Go-Enhanced/releases` 下载最新 Windows 版 `yyb-go-<version>-windows-amd64.zip`（若 GitHub 下载慢，可用 `https://ghproxy.net/https://github.com/...` 镜像；下载后按 Release 的 `checksums.txt` 校验 SHA256）。
2. 解压到 `<WORKSPACE>/byd-sign/yyb/`。
3. **以 `<WORKSPACE>` 为工作目录**启动 `byd-sign/yyb/yyb-go.exe`——YYB Go 会在工作目录生成 `resource/db/yyb.db` 等数据，工作目录错了账号数据会“消失”。首次运行会初始化管理员（见运行目录 `admin_credentials.txt`，或第一个注册用户成为管理员）。
4. 确认服务健康：`curl http://127.0.0.1:8000/health` 返回 `{"code":0,...,"ok":true}`。

**常驻方式（Windows，推荐计划任务）：**

```powershell
$root = '<WORKSPACE>'
$action = New-ScheduledTaskAction -Execute 'cmd.exe' `
  -Argument "/c start `"`" /min `"$root\byd-sign\yyb\yyb-go.exe`"" `
  -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
Register-ScheduledTask -TaskName 'YYBGo' -Action $action -Trigger $trigger -Force
Start-ScheduledTask -TaskName 'YYBGo'
```

关键注意：
- **不要**用 WorkBuddy 的 `run_in_background` 长期托管 yyb-go——UI 上的“后台任务”会残留，且任务/会话清理时进程会被回收；也不要用工具的子进程方式（Start-Process / 后台 shell）托管，WorkBuddy 的工具作业对象会在结束时杀掉它们。
- 若同时保留旧方式（启动文件夹 `YYB-Go.cmd`），只留一种，避免重复启动；重复实例抢不到 8000 端口。
- 服务需要**开机自启 + 保持运行**；重启 yyb-go 不会丢登录态（凭据和 session 持久化在 `resource/db/yyb.db`，会自动续期），只有微信侧明确拒绝 refresh_token 时才需重新扫码。

详细部署与 API 见 `references/yyb-go-setup.md`。

### Step 3. 扫码绑定微信并取得账号 ref

1. 浏览器打开 `http://127.0.0.1:8000`，用管理员账号登录（凭证见 `byd-sign/yyb/admin_credentials.txt`，不要回显密码）。
2. 在账号/扫码页添加微信账号，**用已绑定王朝小程序的微信扫码并确认登录**（电脑微信扫码即可；无需电脑微信在线之后也一直可用）。
3. 验证账号已激活并拿到数字 ID（即 `code_ref`）：

```bash
python - <<'EOF'
import sqlite3
db = r"<WORKSPACE>/resource/db/yyb.db"
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
for r in con.execute("select id, nickname, status from wechat_accounts"):
    print(r)
EOF
```

- 输出中 `status` 应为 `alive`；记下对应账号的 `id`（通常首个账号为 `1`）。
- 若使用多个账号，挑绑定王朝小程序的那个 id 写入配置。
- **常见坑**：若使用短信绑定接口给手机号绑微信，可能返回 `10003 该用户已绑定其他微信号`；不要绕，直接用已绑定王朝账号的那个微信扫码即可。

### Step 4. 配置并试跑

编辑 `<WORKSPACE>/byd-sign/config.json`：

```json
{
  "brand": "dynasty",
  "app_id": "wxa28c31d4ff7ae869",
  "code_provider": "http",
  "code_service_url": "http://127.0.0.1:8000/wxapp/getCode",
  "code_service_auth": "",
  "code_ref": "<上一步的账号 id>",
  "code_app_id": "wxa28c31d4ff7ae869",
  "session_id": "",
  "request_timeout": 30,
  "retries": 2,
  "retry_interval_seconds": 10
}
```

运行：

```bash
python "<WORKSPACE>/byd-sign/byd_sign.py"
```

成功时输出包含一行 `RESULT_JSON={"status": "SUCCESS", "message": "签到成功，连续 N 天，积分 +1", ...}`；当天已签到会返回 `SKIP`（幂等，状态记录在 `byd-sign/sign_status.json`）。日志在 `byd-sign/logs/sign_YYYY-MM-DD.log`。

若失败，对照 `references/troubleshooting.md` 定位（重点：`10020` = session 与绑定微信不匹配 / 未绑定王朝；`50010` = 走错品牌；连接失败 = 取码服务未运行或工作目录不对）。

### Step 5. 开机自启

`YYBGo` 计划任务（Step 2）已覆盖开机自启。若用户环境只能用启动文件夹，则写入：

```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\YYB-Go.cmd
```

内容：`cd /d "<WORKSPACE>"` + `start "" /min "<WORKSPACE>\byd-sign\yyb\yyb-go.exe"`。与计划任务二选一。

### Step 6. 创建 WorkBuddy 每日定时任务

使用 `automation_update`（mode=create）创建/更新：

- `name`：`比亚迪王朝每日签到`
- `scheduleType`：`recurring`
- `rrule`：`FREQ=DAILY;BYHOUR=8;BYMINUTE=0`（按用户要求的时间改，24 小时制）
- `status`：`ACTIVE`
- `cwds`：`["<WORKSPACE>"]`
- `prompt`（把占位符替换为真实绝对路径）：

```text
执行比亚迪王朝小程序每日签到任务。用 Bash 运行：python "<WORKSPACE>/byd-sign/byd_sign.py"。
脚本依赖本地 YYB Go 取码服务（http://127.0.0.1:8000）。脚本会输出一行以 RESULT_JSON= 开头的 JSON，字段 status 为 SUCCESS / SKIP / FAILED，message 为结果说明；日志在 <WORKSPACE>/byd-sign/logs/ 下。
请读取输出并明确向用户汇报：SUCCESS 时说明签到成功、连续天数、获得积分；SKIP 时说明今日已签到及连续天数；FAILED 时说明失败原因（例如取码服务未运行、微信登录态失效、网络错误、接口返回错误）。
如果错误提示取码服务连接失败，先检查 http://127.0.0.1:8000/health；若不通，尝试按计划任务方式启动 <WORKSPACE>/byd-sign/yyb/yyb-go.exe（工作目录 <WORKSPACE>），并提醒用户可能需要用已绑定王朝小程序的微信重新扫码。
不要输出任何 code、token、session_id 或密钥内容。
```

创建后向用户说明：任务只在 **WorkBuddy 运行且电脑开机**时触发；若某天微信登录态失效，需重新扫码。

## 向用户汇报的格式

- 成功：`签到成功，连续 N 天，获得 X 积分`
- 已签：`今日已签到（无需重复），连续 N 天`
- 失败：`签到失败：<原因>` + 下一步建议（检查取码服务 / 重新扫码 / 网络）

## 参考文件

- `references/protocol.md`：王朝小程序加密与请求协议细节（排障/维护用）
- `references/yyb-go-setup.md`：YYB Go 部署、API、数据库与常驻运行细节
- `references/troubleshooting.md`：错误码与常见问题速查
- `scripts/byd_sign.py`：签到脚本（已含协议实现）
- `assets/config.template.json`：配置模板
