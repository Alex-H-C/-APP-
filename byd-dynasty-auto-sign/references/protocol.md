# 比亚迪王朝小程序协议要点（维护参考）

> 以下内容由对「比亚迪王朝」微信小程序（AppID `wxa28c31d4ff7ae869`）解包核对得到，仅用于协议研究与个人账号自动化。所有密钥常量已在 `scripts/byd_sign.py` 顶部定义，本文不重复贴出。

## 1. 调用链

1. `POST http://127.0.0.1:8000/wxapp/getCode`
   - 本地 YYB Go 服务用已登录的微信账号为目标小程序生成一次性 `code`。
   - 请求体：`{"ref": "<账号ID>", "app_id": "wxa28c31d4ff7ae869"}`；可选 `Authorization` 头（`config.code_service_auth`）。
2. `POST https://weixin90.bydauto.com.cn/?service=mina.decryptCode`（Appkey=`wcMinaApi`）
   - 请求体加密 JSON：`{"code": "<code>"}`
   - 返回 `ret: 200` 且 `data.session_id` 非空。
3. `POST https://common-mina-gateway.bydauto.com/dynasty/commonUc/activity/sign/signIn`（Appkey=`common_mina`）
   - 请求体加密 JSON：`{"session_id": "...", "check_login": 1, "date": "", "isCard": "0"}`
   - 返回 `ret: 200`；`data.duplicate=true` 表示今日已签；`data.durationDays` 为连续天数，`data.integral` 为本次积分。

## 2. 请求头（两个业务接口通用）

| Header | 说明 |
|---|---|
| `Appkey` | 登录域名 `wcMinaApi`；网关 `common_mina` |
| `Nonce` | 16 位随机字符，字符集 `ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678` |
| `Curtime` | 当前 Unix 时间戳（秒） |
| `Checksum` | `sha256(AppSecret + Nonce + Curtime)` 小写 hex |
| `Algo` | `1` |
| `version` | `590` |
| `x-clienttraceid` | `mina-<uuid4>` |
| `Content-Type` | 表单文本，由 requests 的 `data=` 发送 base64 字符串 |

## 3. 请求/响应体加密

- 算法：AES-128-CBC + PKCS7 padding。
- Key/IV：ASCII 字符串直接作为 16 字节 key/iv（每个 Appkey 一套，见 `byd_sign.py` 中 `LOGIN_CTX`、`GW_CTX`）。
- 请求：明文 JSON（`ensure_ascii=False`，紧凑 `separators=(",",":")`）→ PKCS7 → AES-CBC → Base64 字符串，直接作为 HTTP body 发送。
- 响应：优先按 Base64 文本 AES 解密后 `json.loads`；兼容服务端直接返回明文 JSON。

## 4. 幂等与状态

- `byd-dynasty-auto-sign/scripts/byd_sign.py` 运行前检查 `sign_status.json`：若 `date` 为今天且 `signed=true`，直接返回 `SKIP`，不再请求接口。
- 脚本成功或接口提示已签时写回状态文件。
- 输出固定带一行 `RESULT_JSON=`，供 WorkBuddy 定时任务解析汇报。
- 日志：`logs/sign_YYYY-MM-DD.log`（不写 code/session 等敏感值）。
