# -APP-

> 目的只有一个，自动拿积分。

**在线教程：<https://alex-h-c.github.io/-APP-/>**

比亚迪**王朝网小程序**每日自动签到：WorkBuddy 定时任务 + 本地 YYB Go 取码服务 + 一个只依赖 `requests` / `pycryptodome` 的签到脚本。

## 先看教程

打开 **<https://alex-h-c.github.io/-APP-/>**，或下载 [`index.html`](index.html) 到本地双击打开（无需联网资源）。

- 按先后顺序拆成 **7 步**：依赖 → 取码服务 → 扫码绑定 → 配置试跑 → 开机自启 → 定时任务 → 维护速查
- 每一步都写了：**要做什么（可复制命令） / 成功标志 / 出错怎么办（检查 + 解决）**
- 顶部带进度条（自动记住完成到哪步）、步骤导航、错误速查表

## 一键使用（WorkBuddy）

1. 安装技能：把 `byd-dynasty-auto-sign/` 整个文件夹复制到 `~/.workbuddy/skills/`（或把 `dist/byd-dynasty-auto-sign.zip` 解压到该目录）。
2. 在 WorkBuddy 里说一句：

   > 用 `byd-dynasty-auto-sign` 技能，帮我从零配置比亚迪王朝每日自动签到，时间定在每天 08:00，今天先试跑一次并告诉我结果。

3. 按技能提示用**已绑定王朝小程序的微信**扫码、确认，之后每天定时执行并汇报：`签到成功，连续 N 天，积分 +X` / `今日已签到` / 失败原因。

## 仓库结构

```
.
├── index.html                     # 图文部署指南（含每一步报错检查与解决方案）
├── byd-dynasty-auto-sign/         # WorkBuddy 技能
│   ├── SKILL.md                   # 技能说明与完整流程
│   ├── scripts/byd_sign.py        # 签到脚本（协议实现 + 幂等 + RESULT_JSON 输出）
│   ├── assets/config.template.json
│   └── references/                # 协议细节 / YYB Go 部署 / 故障排查
├── dist/byd-dynasty-auto-sign.zip # 可直接分发的技能包
└── LICENSE
```

## 范围与提醒

- 仅支持 **王朝网小程序**（AppID `wxa28c31d4ff7ae869`）；海洋网等其它入口可能返回 `50010`，请勿混用。
- 取码服务 YYB Go Enhanced（[525815266/YYB-Go-Enhanced](https://github.com/525815266/YYB-Go-Enhanced)）只监听 `127.0.0.1:8000`，不要暴露公网；不要把 `admin_credentials.txt`、`yyb.db` 或日志中的凭据分享给他人。
- 请保持低频调用（每天一次），勿高频刷接口。协议可能随小程序更新失效，本项目仅供个人学习与自动化研究使用，使用风险自负。
