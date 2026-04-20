# Telegram Codex Folder Bot

一个运行在 macOS 上的 Telegram 远程控制 bot。

它把 Telegram 私聊消息转成受限的本地操作，适合做目录管理、固定命令执行、应用启动，以及通过本机 `codex` CLI 处理自然语言请求。

## Features

- 受控目录内的文件管理：`ls`、`tree`、`cat`、`get`、`mkdir`、`write`、`append`、`rm`、`mv`
- 打开本机应用或受控目录中的文件/目录
- 通过白名单精确停止指定进程
- 通过白名单别名执行固定命令
- Telegram 文档上传到受控目录
- 基于 TOTP 的短时授权
- 审计日志
- 自然语言消息转发给本机 `codex exec`，由 Codex 在本地工作目录中处理
- Wake-on-LAN 辅助脚本

## Security Model

- 只接受 Telegram 私聊
- 只接受 `ALLOWED_CHAT_IDS` 白名单中的 chat id
- 高风险操作必须先 `/auth <6-digit-code>`
- TOTP 动态码授权有时效，默认 30 分钟
- `/pkill` 仅允许 `ALLOWED_PROCESS_NAMES`
- `/exec` 仅允许 `EXEC_ALLOWLIST_JSON` 中定义的别名
- 所有文件路径限制在 `CONTROL_ROOT` 内
- 审计日志写入 `AUDIT_LOG_PATH`

## Commands

- `/start`
- `/auth <code>`
- `/logout`
- `/pwd`
- `/ls [path]`
- `/tree [path] [depth]`
- `/cat <file>`
- `/get <file>`
- `/open <AppName | relative_path>`
- `/pkill <process_name>`
- `/exec <alias>`
- `/mkdir <dir>`
- `/write <file>` then newline + content
- `/append <file>` then newline + content
- upload a Telegram document with `caption` set to the target directory
- `/rm <path>`
- `/mv <src> <dst>`
- `/wakeinfo`

Plain text messages are also supported. When `AI_BACKEND=codex_cli`, non-command text is sent to the local `codex exec` process.

## Project Layout

- `bot.py`: main Telegram bot
- `wake_sender.py`: Wake-on-LAN helper
- `run_bot.sh`: launcher script used by `launchd`
- `com.telegram-folder-bot.plist`: generic LaunchAgent template
- `.env.example`: configuration template

## Requirements

- macOS
- Python 3.12+
- a Telegram bot token
- a TOTP authenticator app
- optional: local `codex` CLI if you want natural-language control without OpenAI API

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
mkdir -p data
```

Edit `.env`:

```env
TELEGRAM_BOT_TOKEN=your_bot_token
ALLOWED_CHAT_IDS=123456789
TOTP_SECRET=YOUR_BASE32_SECRET
TOTP_ISSUER=TelegramFolderBot
TOTP_ACCOUNT_NAME=my-mac
AUTH_TTL_SECONDS=1800
ALLOWED_PROCESS_NAMES=ToDesk
CONTROL_ROOT=~/telegram-codex-folder-bot/data
MAX_TEXT_FILE_SIZE=65536
MAX_TREE_DEPTH=3
AUDIT_LOG_PATH=~/telegram-codex-folder-bot/audit.log
EXEC_ALLOWLIST_JSON={"todesk_status":["pgrep","-x","ToDesk"],"sleep_display":["pmset","displaysleepnow"]}
AI_BACKEND=codex_cli
CODEX_CLI_PATH=/opt/homebrew/bin/codex
CODEX_WORKDIR=~/telegram-codex-folder-bot/data
CODEX_SANDBOX_MODE=workspace-write
OPENAI_API_KEY=
OPENAI_MODEL=gpt-5.2-codex
OPENAI_MAX_ACTIONS=4
WAKE_MAC_ADDRESS=AA:BB:CC:DD:EE:FF
WAKE_BROADCAST_IP=255.255.255.255
WAKE_PORT=9
```

## Running

```bash
source .venv/bin/activate
python3 bot.py
```

Before high-risk actions:

```text
/auth 123456
```

## TOTP

Use any standard Authenticator app. The bot accepts only TOTP-based dynamic codes for `/auth`.

## Natural Language via Codex CLI

If `AI_BACKEND=codex_cli`, plain text messages such as these are passed to local Codex:

```text
Open ToDesk
List files in the current directory
Create hello.txt with content hello world
Show hello.txt
Run todesk_status
```

This path uses local `codex exec`, not the OpenAI API.

## launchd

The repository includes a generic LaunchAgent template: [`com.telegram-folder-bot.plist`](./com.telegram-folder-bot.plist)

Replace every `__PROJECT_PATH__` with your absolute project path, then install:

```bash
chmod +x /absolute/path/to/project/run_bot.sh
mkdir -p ~/Library/LaunchAgents
cp /absolute/path/to/project/com.telegram-folder-bot.plist ~/Library/LaunchAgents/
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.telegram-folder-bot.plist 2>/dev/null || true
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.telegram-folder-bot.plist
launchctl enable gui/$(id -u)/com.telegram-folder-bot
launchctl kickstart -k gui/$(id -u)/com.telegram-folder-bot
```

Check status:

```bash
launchctl print gui/$(id -u)/com.telegram-folder-bot
tail -f /absolute/path/to/project/launchd.out.log
tail -f /absolute/path/to/project/launchd.err.log
```

## Wake-on-LAN

Enable WoL on the Mac:

```bash
sudo pmset -a womp 1
pmset -g | grep womp
```

Then send the magic packet from another always-on device:

```bash
python3 wake_sender.py AA:BB:CC:DD:EE:FF
```

## Notes

- Sleeping Macs cannot receive Telegram messages directly; wake and control are separate flows.
- Avoid exposing your entire home directory. Use a dedicated `CONTROL_ROOT`.
- Keep `.env` private. It is intentionally excluded from git.
