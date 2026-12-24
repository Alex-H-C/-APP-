# YYB Go Enhanced 部署与运行参考

## 获取与启动

- 仓库：`https://github.com/525815266/YYB-Go-Enhanced`（Releases 下载 `yyb-go-<version>-windows-amd64.zip`，本流程验证版本 v0.3.27）。
- 下载源可能被网络拦截，可尝试镜像前缀 `https://ghproxy.net/`，并核对 `checksums.txt`。
- 解压目录建议：`<WORKSPACE>/byd-sign/yyb/`。
- **工作目录必须固定为项目根**（如 `<WORKSPACE>`）：服务会在工作目录下读写 `resource/db/yyb.db`、`auth.db` 与日志；换工作目录等于换了一份空数据库，账号全部丢失。
- 默认只监听本机回环 `127.0.0.1:8000`，不需要也不建议对外暴露。

## 首次初始化

- 启动后浏览器打开 `http://127.0.0.1:8000`；管理员凭证见运行目录生成的 `admin_credentials.txt`（未预设时也可按“第一个注册用户成为管理员”的规则初始化）。
- 控制台添加/扫码登录微信：用**已绑定比亚迪王朝小程序**的那个微信扫二维码，手机确认登录。
- 后续操作都在控制台完成（账号状态、二维码、日志、设置）。可直接调用 `GET /qr?as_base64=true` 获取二维码图片用于展示给用户扫码。

## 常用接口

- `GET /health` → `{"code":0,"msg":"success","data":{"ok":true}}`
- `POST /wxapp/getCode`，JSON：`{"ref":"<账号数字ID或别名>", "app_id":"wxa28c31d4ff7ae869"}`
  - 返回体里 `data.result.code` / `data.code` 为一次性 code；`byd_sign.py` 通过 `config.code_ref` 指定账号。
  - 只有**小程序** AppID 才可走 `/wxapp/getCode`；不要把网站/公众号 AppID 传进来。
- 其它管理接口、热调参数、通知配置见仓库 `README.md` 与 `docs/`。

## 账号状态与数据

数据库位置随工作目录：`<WORKSPACE>/resource/db/yyb.db`（SQLite）。只读检查：

```bash
python - <<'EOF'
import sqlite3
db = r"<WORKSPACE>/resource/db/yyb.db"
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
for r in con.execute("select id, nickname, status, last_checked_at from wechat_accounts"):
    print(r)
for r in con.execute("select datetime(created_at/1000,'unixepoch','+8 hours'), event, substr(coalesce(message,''),1,60) from system_logs order by id desc limit 5"):
    print(r)
EOF
```

- `wechat_accounts.status` 为 `alive` 表示可用；`sessions.expires_at` 为会话过期时间。
- `keepalive.renewed` 日志表示后台自动续期正常。
- 凭据、设备标识、session 均在库中持久化；**重启服务通常无需重新扫码**，仅当微信侧明确拒绝 refresh_token 或提示“需补授权”时才需在控制台重新扫码。
- 若 `status` 异常：先在控制台看账号详情，按提示重扫；不要直接删库。

## 常驻运行注意（Windows）

- 推荐用“计划任务 + 登录触发 + 指定 WorkingDirectory”（见 SKILL.md Step 2）。
- 也可用启动文件夹脚本（`start "" /min ...`），**二选一**，避免两个实例抢 8000 端口。
- **不要依赖 WorkBuddy 的后台任务 UI / 工具子进程托管常驻服务**：后台 shell 属于会话级，清理或结束后进程会退出；面板里残留的“运行中”条目可点垃圾桶清掉，不影响独立进程。
- 迁移已有服务：先停旧进程，再用独立方式重启；健康检查 `/health` 与只读查询数据库 `alive` 双重确认，最后跑一次 `byd_sign.py` 验证全链路。
