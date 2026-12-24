#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""比亚迪王朝小程序每日签到脚本（WorkBuddy 定时任务版）

协议来源：对「比亚迪王朝」微信小程序（wxa28c31d4ff7ae869）解包核对。
流程：
  1. 向本地 YYB Go 取码服务获取指定微信账号的王朝小程序 code；
  2. 用王朝登录域名 weixin90.bydauto.com.cn 的 mina.decryptCode 换 session_id；
  3. 用统一网关 common-mina-gateway.bydauto.com/dynasty 的
     commonUc/activity/sign/signIn 完成签到；
  4. 记录当日幂等状态。

配置见同目录 config.json。脚本只依赖 requests 和 pycryptodome。
"""

from __future__ import annotations

import base64
import hashlib
import json
import random
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATUS_PATH = BASE_DIR / "sign_status.json"
LOG_DIR = BASE_DIR / "logs"

# ===== 比亚迪王朝小程序协议常量（来自解包源码） =====
APPID = "wxa28c31d4ff7ae869"
LOGIN_HOST = "https://weixin90.bydauto.com.cn"
GATEWAY_HOST = "https://common-mina-gateway.bydauto.com/dynasty"
DECRYPT_CODE_URL = LOGIN_HOST + "/?service=mina.decryptCode"
SIGN_URL = GATEWAY_HOST + "/commonUc/activity/sign/signIn"
APP_VERSION = "590"

# 登录域名凭据：Appkey=wcMinaApi
LOGIN_KEY = b"6298134637481073"
LOGIN_IV = b"PacWxpOwHnVgsQrh"
LOGIN_APPKEY = "wcMinaApi"
LOGIN_SECRET = "wAWUW(jC6bZ%)Hhs"

# 统一网关凭据：Appkey=common_mina
GW_KEY = b"3x!5Q#K1NQ@6X~FC"
GW_IV = b"bi@td8Rp%jG^fC!D"
GW_APPKEY = "common_mina"
GW_SECRET = "yD9%R7wnjzEn#CCS"

NONCE_CHARS = "ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678"

DEFAULT_CONFIG: dict[str, Any] = {
    "brand": "dynasty",
    "app_id": APPID,
    "code_provider": "http",
    "code_service_url": "http://127.0.0.1:8000/wxapp/getCode",
    "code_service_auth": "",
    "code_ref": "1",
    "code_app_id": APPID,
    "session_id": "",
    "request_timeout": 30,
    "retries": 2,
    "retry_interval_seconds": 10,
}


def log(message: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    line = "[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message)
    print(line, flush=True)
    with (LOG_DIR / ("sign_%s.log" % datetime.now().strftime("%Y-%m-%d"))).open(
        "a", encoding="utf-8"
    ) as handle:
        handle.write(line + "\n")


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(
            json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        log("已生成默认配置：%s" % CONFIG_PATH)
    config = dict(DEFAULT_CONFIG)
    config.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    return config


def _aes_encrypt(key: bytes, iv: bytes, payload: dict[str, Any]) -> str:
    plain = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return base64.b64encode(cipher.encrypt(pad(plain.encode("utf-8"), AES.block_size))).decode()


def _aes_decrypt(key: bytes, iv: bytes, ciphertext: str) -> str:
    raw = base64.b64decode(ciphertext.strip().strip('"'))
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return unpad(cipher.decrypt(raw), AES.block_size).decode("utf-8")


def _headers(appkey: str, secret: str) -> dict[str, str]:
    nonce = "".join(random.choice(NONCE_CHARS) for _ in range(16))
    curtime = str(int(time.time()))
    checksum = hashlib.sha256((secret + nonce + curtime).encode("utf-8")).hexdigest().lower()
    return {
        "Appkey": appkey,
        "Nonce": nonce,
        "Curtime": curtime,
        "Checksum": checksum,
        "Algo": "1",
        "x-clienttraceid": "mina-%s" % uuid.uuid4(),
        "version": APP_VERSION,
    }


def post_encrypted(
    url: str,
    ctx: tuple[bytes, bytes, str, str],
    payload: dict[str, Any],
    timeout: int,
) -> dict[str, Any]:
    """ctx = (aes_key, aes_iv, appkey, appsecret)"""
    key, iv, appkey, secret = ctx
    response = requests.post(
        url,
        headers=_headers(appkey, secret),
        data=_aes_encrypt(key, iv, payload),
        timeout=timeout,
        proxies={"http": None, "https": None},
    )
    response.raise_for_status()
    text = response.text.strip()
    try:
        return json.loads(_aes_decrypt(key, iv, text))
    except Exception:
        # 兼容服务端明文 JSON 返回
        try:
            return json.loads(text)
        except Exception:
            return {"_http_status": response.status_code, "_raw": text[:300]}


LOGIN_CTX = (LOGIN_KEY, LOGIN_IV, LOGIN_APPKEY, LOGIN_SECRET)
GW_CTX = (GW_KEY, GW_IV, GW_APPKEY, GW_SECRET)


def extract_code(data: Any) -> str | None:
    """兼容 YYB-Go、wx_server 和原仓库本地接口三种返回格式。"""
    if not isinstance(data, dict):
        return None
    inner = data.get("data") if isinstance(data.get("data"), dict) else {}
    result = inner.get("result") if isinstance(inner.get("result"), dict) else {}
    candidates = [
        result.get("code"),
        inner.get("code"),
        data.get("code"),
        (data.get("result") or {}).get("code") if isinstance(data.get("result"), dict) else None,
    ]
    for value in candidates:
        if isinstance(value, str) and value and value.lower() != "null":
            return value
    return None


def get_code(config: dict[str, Any]) -> str:
    provider = config.get("code_provider", "http")
    timeout = int(config.get("request_timeout", 30))
    if provider == "manual":
        code_file = BASE_DIR / "code.txt"
        if not code_file.exists():
            raise RuntimeError("manual 模式需要在 code.txt 中写入一次性 code")
        code = code_file.read_text(encoding="utf-8").strip()
        if not code:
            raise RuntimeError("code.txt 为空")
        return code

    url = config.get("code_service_url", "")
    if not url:
        raise RuntimeError("未配置 code_service_url")
    headers = {"Content-Type": "application/json"}
    if config.get("code_service_auth"):
        headers["Authorization"] = str(config["code_service_auth"])
    body = {
        "ref": str(config.get("code_ref", "")),
        "app_id": str(config.get("code_app_id") or config.get("app_id") or APPID),
    }
    if url.endswith("/login") or "/login?" in url:
        response = requests.get(
            url,
            params={"appId": body["app_id"]},
            headers=headers,
            timeout=timeout,
            proxies={"http": None, "https": None},
        )
    else:
        response = requests.post(
            url,
            json=body,
            headers=headers,
            timeout=timeout,
            proxies={"http": None, "https": None},
        )
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError:
        data = {"code": response.text.strip().strip('"')}
    code = extract_code(data)
    if not code:
        # 取码失败时避免打印任何敏感内容
        msg = data.get("msg") if isinstance(data, dict) else ""
        raise RuntimeError("取 code 服务返回无效结果：%s" % (msg or str(data)[:200]))
    return code


def already_signed_today() -> bool:
    if not STATUS_PATH.exists():
        return False
    try:
        status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return False
    return status.get("date") == datetime.now().strftime("%Y-%m-%d") and status.get(
        "signed"
    ) is True


def mark_signed(days: int, integral: int = 0) -> None:
    STATUS_PATH.write_text(
        json.dumps(
            {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "signed": True,
                "duration_days": days,
                "integral": integral,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def run() -> dict[str, Any]:
    config = load_config()
    result: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "status": "FAILED",
        "message": "",
    }
    if already_signed_today():
        result.update(status="SKIP", message="今日已签到，跳过")
        log(result["message"])
        return result

    retries = max(0, int(config.get("retries", 2)))
    interval = int(config.get("retry_interval_seconds", 10))
    timeout = int(config.get("request_timeout", 30))

    def with_retries(func, label: str):
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                return func()
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                log("%s失败（第 %d/%d 次）：%s" % (label, attempt + 1, retries + 1, exc))
                if attempt < retries:
                    time.sleep(interval)
        raise RuntimeError("%s最终失败：%s" % (label, last_error))

    session_id = str(config.get("session_id", "") or "")
    if session_id:
        log("使用配置中的 session_id")
    else:
        code = with_retries(lambda: get_code(config), "获取微信 code")
        log("获取微信 code 成功")
        decrypt_resp = with_retries(
            lambda: post_encrypted(DECRYPT_CODE_URL, LOGIN_CTX, {"code": code}, timeout),
            "换取 session_id",
        )
        data = decrypt_resp.get("data") if isinstance(decrypt_resp.get("data"), dict) else {}
        session_id = str(data.get("session_id") or decrypt_resp.get("session_id") or "")
        if decrypt_resp.get("ret") != 200 or not session_id:
            raise RuntimeError(
                "换取 session_id 失败：ret=%s msg=%s"
                % (decrypt_resp.get("ret"), decrypt_resp.get("msg", ""))
            )
        log("换取 session_id 成功")

    response = with_retries(
        lambda: post_encrypted(
            SIGN_URL,
            GW_CTX,
            {
                "session_id": session_id,
                "check_login": 1,
                "date": "",
                "isCard": "0",
            },
            timeout,
        ),
        "执行签到",
    )
    ret = response.get("ret")
    data = response.get("data") if isinstance(response.get("data"), dict) else {}
    msg = str(response.get("msg") or "")
    days = int(data.get("durationDays") or 0)
    integral = int(data.get("integral") or 0)

    if ret == 200:
        if data.get("duplicate") is True:
            mark_signed(days, integral)
            result.update(
                status="SKIP",
                message="今日已签到，连续 %d 天" % days if days else "今日已签到",
                duration_days=days,
            )
        else:
            mark_signed(days, integral)
            parts = ["签到成功"]
            if days:
                parts.append("连续 %d 天" % days)
            if integral:
                parts.append("积分 +%d" % integral)
            result.update(
                status="SUCCESS",
                message="，".join(parts),
                duration_days=days,
                integral=integral,
            )
    elif any(key in msg for key in ("已签到", "重复", "already", "duplicate")):
        mark_signed(days, integral)
        result.update(
            status="SKIP",
            message="今日已签到（%s）" % msg,
            duration_days=days,
        )
    elif ret == 10020:
        result.update(
            status="FAILED",
            message="签到失败：session 无效或该微信未绑定王朝小程序（ret=%s %s）" % (ret, msg),
        )
    else:
        result.update(status="FAILED", message="签到失败 ret=%s msg=%s" % (ret, msg))
    log(result["message"])
    return result


def main() -> int:
    try:
        result = run()
    except Exception as exc:  # noqa: BLE001
        log("任务异常：%s" % exc)
        print("RESULT_JSON=" + json.dumps({"status": "FAILED", "message": str(exc)}, ensure_ascii=False), flush=True)
        return 1
    print("RESULT_JSON=" + json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result["status"] in ("SUCCESS", "SKIP") else 1


if __name__ == "__main__":
    sys.exit(main())
