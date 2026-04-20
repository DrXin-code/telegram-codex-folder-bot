import asyncio
import json
import logging
import os
import shutil
import subprocess
import shlex
import socket
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from dotenv import load_dotenv
import pyotp
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)


load_dotenv()
logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    level=logging.INFO,
)
LOGGER = logging.getLogger(__name__)

TOKEN = ""
ALLOWED_CHAT_IDS = {
    int(item.strip())
    for item in os.environ.get("ALLOWED_CHAT_IDS", "").split(",")
    if item.strip()
}
CONTROL_ROOT = Path(os.environ.get("CONTROL_ROOT", ".")).expanduser().resolve()
MAX_TEXT_FILE_SIZE = int(os.environ.get("MAX_TEXT_FILE_SIZE", "65536"))
MAX_TREE_DEPTH = int(os.environ.get("MAX_TREE_DEPTH", "3"))
WAKE_MAC_ADDRESS = os.environ.get("WAKE_MAC_ADDRESS", "").strip()
WAKE_BROADCAST_IP = os.environ.get("WAKE_BROADCAST_IP", "255.255.255.255").strip()
WAKE_PORT = int(os.environ.get("WAKE_PORT", "9"))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "").strip()
TOTP_SECRET = os.environ.get("TOTP_SECRET", "").strip().replace(" ", "")
TOTP_ISSUER = os.environ.get("TOTP_ISSUER", "TelegramFolderBot").strip() or "TelegramFolderBot"
TOTP_ACCOUNT_NAME = os.environ.get("TOTP_ACCOUNT_NAME", "default").strip() or "default"
AUTH_TTL_SECONDS = int(os.environ.get("AUTH_TTL_SECONDS", "600"))
ALLOWED_PROCESS_NAMES = {
    item.strip() for item in os.environ.get("ALLOWED_PROCESS_NAMES", "").split(",") if item.strip()
}
AUDIT_LOG_PATH = Path(os.environ.get("AUDIT_LOG_PATH", "./audit.log")).expanduser()
EXEC_ALLOWLIST: dict[str, list[str]] = {}
TOTP = pyotp.TOTP(TOTP_SECRET) if TOTP_SECRET else None
AI_BACKEND = os.environ.get("AI_BACKEND", "codex_cli").strip() or "codex_cli"
CODEX_CLI_PATH = os.environ.get("CODEX_CLI_PATH", "codex").strip() or "codex"
CODEX_WORKDIR = Path(os.environ.get("CODEX_WORKDIR", str(CONTROL_ROOT))).expanduser()
CODEX_SANDBOX_MODE = os.environ.get("CODEX_SANDBOX_MODE", "workspace-write").strip() or "workspace-write"
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.2-codex").strip() or "gpt-5.2-codex"
OPENAI_MAX_ACTIONS = int(os.environ.get("OPENAI_MAX_ACTIONS", "4"))
AUTH_SESSIONS: dict[int, float] = {}


def reload_config() -> None:
    global TOKEN, ALLOWED_CHAT_IDS, CONTROL_ROOT
    global MAX_TEXT_FILE_SIZE, MAX_TREE_DEPTH
    global WAKE_MAC_ADDRESS, WAKE_BROADCAST_IP, WAKE_PORT
    global ADMIN_PASSWORD, TOTP_SECRET, TOTP_ISSUER, TOTP_ACCOUNT_NAME
    global AUTH_TTL_SECONDS, ALLOWED_PROCESS_NAMES
    global AUDIT_LOG_PATH, EXEC_ALLOWLIST, TOTP
    global AI_BACKEND, CODEX_CLI_PATH, CODEX_WORKDIR, CODEX_SANDBOX_MODE
    global OPENAI_API_KEY, OPENAI_MODEL, OPENAI_MAX_ACTIONS

    load_dotenv(override=True)
    TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    ALLOWED_CHAT_IDS = {
        int(item.strip())
        for item in os.environ.get("ALLOWED_CHAT_IDS", "").split(",")
        if item.strip()
    }
    CONTROL_ROOT = Path(os.environ.get("CONTROL_ROOT", ".")).expanduser().resolve()
    MAX_TEXT_FILE_SIZE = int(os.environ.get("MAX_TEXT_FILE_SIZE", "65536"))
    MAX_TREE_DEPTH = int(os.environ.get("MAX_TREE_DEPTH", "3"))
    WAKE_MAC_ADDRESS = os.environ.get("WAKE_MAC_ADDRESS", "").strip()
    WAKE_BROADCAST_IP = os.environ.get("WAKE_BROADCAST_IP", "255.255.255.255").strip()
    WAKE_PORT = int(os.environ.get("WAKE_PORT", "9"))
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "").strip()
    TOTP_SECRET = os.environ.get("TOTP_SECRET", "").strip().replace(" ", "")
    TOTP_ISSUER = os.environ.get("TOTP_ISSUER", "TelegramFolderBot").strip() or "TelegramFolderBot"
    TOTP_ACCOUNT_NAME = os.environ.get("TOTP_ACCOUNT_NAME", "default").strip() or "default"
    AUTH_TTL_SECONDS = int(os.environ.get("AUTH_TTL_SECONDS", "600"))
    ALLOWED_PROCESS_NAMES = {
        item.strip()
        for item in os.environ.get("ALLOWED_PROCESS_NAMES", "").split(",")
        if item.strip()
    }
    AUDIT_LOG_PATH = Path(os.environ.get("AUDIT_LOG_PATH", "./audit.log")).expanduser()
    try:
        parsed = json.loads(os.environ.get("EXEC_ALLOWLIST_JSON", "{}"))
        EXEC_ALLOWLIST = {
            str(alias): [str(arg) for arg in argv]
            for alias, argv in parsed.items()
            if isinstance(alias, str) and isinstance(argv, list) and argv and all(isinstance(arg, str) for arg in argv)
        }
    except json.JSONDecodeError:
        LOGGER.warning("Invalid EXEC_ALLOWLIST_JSON, using empty allowlist")
        EXEC_ALLOWLIST = {}
    TOTP = pyotp.TOTP(TOTP_SECRET) if TOTP_SECRET else None
    AI_BACKEND = os.environ.get("AI_BACKEND", "codex_cli").strip() or "codex_cli"
    CODEX_CLI_PATH = os.environ.get("CODEX_CLI_PATH", "codex").strip() or "codex"
    CODEX_WORKDIR = Path(os.environ.get("CODEX_WORKDIR", str(CONTROL_ROOT))).expanduser()
    CODEX_SANDBOX_MODE = os.environ.get("CODEX_SANDBOX_MODE", "workspace-write").strip() or "workspace-write"
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.2-codex").strip() or "gpt-5.2-codex"
    OPENAI_MAX_ACTIONS = int(os.environ.get("OPENAI_MAX_ACTIONS", "4"))


def require_allowed(update: Update) -> bool:
    chat_id = update.effective_chat.id if update.effective_chat else None
    chat_type = update.effective_chat.type if update.effective_chat else None
    return chat_type == "private" and (not ALLOWED_CHAT_IDS or chat_id in ALLOWED_CHAT_IDS)


def guard_chat(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not require_allowed(update):
            audit_event(update, "rejected", "chat_not_allowed", command_label(update))
            await update.effective_message.reply_text("unauthorized")
            return
        return await func(update, context)

    return wrapper


def require_auth(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat_id = update.effective_chat.id if update.effective_chat else None
        if not is_chat_authorized(chat_id):
            audit_event(update, "rejected", "auth_required", command_label(update))
            await update.effective_message.reply_text("auth required: /auth <code_or_password>")
            return
        return await func(update, context)

    return wrapper


def is_chat_authorized(chat_id: int | None) -> bool:
    if not TOTP:
        return True
    if chat_id is None:
        return False
    expires_at = AUTH_SESSIONS.get(chat_id, 0)
    if expires_at <= time.time():
        AUTH_SESSIONS.pop(chat_id, None)
        return False
    return True


def grant_auth(chat_id: int) -> None:
    AUTH_SESSIONS[chat_id] = time.time() + AUTH_TTL_SECONDS


def has_auth_method() -> bool:
    return bool(TOTP)


def verify_auth_token(token: str) -> str | None:
    normalized = token.strip().replace(" ", "")
    if TOTP and TOTP.verify(normalized, valid_window=1):
        return "totp"
    return None


def current_totp_uri() -> str | None:
    if not TOTP:
        return None
    return TOTP.provisioning_uri(name=TOTP_ACCOUNT_NAME, issuer_name=TOTP_ISSUER)


def require_openai(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not OPENAI_API_KEY:
            audit_event(update, "rejected", "openai_not_configured", command_label(update))
            await update.effective_message.reply_text("OPENAI_API_KEY is not configured")
            return
        return await func(update, context)

    return wrapper


def require_ai_backend(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if AI_BACKEND == "codex_cli":
            if not shutil.which(CODEX_CLI_PATH):
                audit_event(update, "rejected", "codex_cli_not_found", command_label(update))
                await update.effective_message.reply_text("codex CLI is not available")
                return
        elif AI_BACKEND == "openai_api":
            if not OPENAI_API_KEY:
                audit_event(update, "rejected", "openai_not_configured", command_label(update))
                await update.effective_message.reply_text("OPENAI_API_KEY is not configured")
                return
        else:
            audit_event(update, "rejected", f"invalid_ai_backend:{AI_BACKEND}", command_label(update))
            await update.effective_message.reply_text("invalid AI_BACKEND configuration")
            return
        return await func(update, context)

    return wrapper


def resolve_control_path(raw_path: str | None) -> Path:
    candidate = CONTROL_ROOT if not raw_path else (CONTROL_ROOT / raw_path).expanduser()
    resolved = candidate.resolve()
    if resolved != CONTROL_ROOT and CONTROL_ROOT not in resolved.parents:
        raise ValueError("path escapes CONTROL_ROOT")
    return resolved


def extract_response_text(payload: dict) -> str:
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text
    fragments: list[str] = []
    for item in payload.get("output", []):
        if item.get("type") != "message":
            continue
        for content in item.get("content", []):
            text = content.get("text")
            if isinstance(text, str):
                fragments.append(text)
    return "".join(fragments).strip()


def run_codex_cli(user_text: str) -> str:
    CODEX_WORKDIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="codex-telegram-", suffix=".txt", delete=False) as temp_output:
        output_path = temp_output.name
    prompt = (
        "You are operating through a Telegram-controlled Codex CLI bridge. "
        "Work only inside the current workspace unless explicitly asked otherwise. "
        "Be concise in the final message. "
        "If you modify files, say what changed. "
        "User request:\n"
        f"{user_text}"
    )
    cmd = [
        CODEX_CLI_PATH,
        "exec",
        "--skip-git-repo-check",
        "-C",
        str(CODEX_WORKDIR),
        "--sandbox",
        CODEX_SANDBOX_MODE,
        "-o",
        output_path,
        prompt,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        result = Path(output_path).read_text(encoding="utf-8").strip()
        return result or "done"
    finally:
        Path(output_path).unlink(missing_ok=True)


def plan_with_openai(user_text: str) -> dict:
    instructions = (
        "You are a local Mac automation planner. "
        "Return JSON only. "
        "Never invent capabilities. "
        "Allowed action types are: reply, pwd, ls, tree, cat, open, pkill, exec, mkdir, write, append, rm, mv, wake. "
        "Use only relative paths for filesystem actions. "
        f"Use at most {OPENAI_MAX_ACTIONS} actions. "
        "For open app actions, set target_kind to app and target to the exact app name. "
        "For opening files or folders, set target_kind to path and target to a relative path under CONTROL_ROOT. "
        "For exec actions, use only an alias name, not shell syntax. "
        "For destructive actions, only emit them when the user clearly requested them."
    )
    schema_hint = {
        "reply": "string for the user",
        "actions": [
            {
                "type": "reply|pwd|ls|tree|cat|open|pkill|exec|mkdir|write|append|rm|mv|wake",
                "path": "optional relative path",
                "depth": "optional integer for tree",
                "target_kind": "optional app|path for open",
                "target": "optional target string",
                "alias": "optional exec alias",
                "process_name": "optional pkill process name",
                "src": "optional relative source path",
                "dst": "optional relative destination path",
                "content": "optional file body",
            }
        ],
    }
    body = {
        "model": OPENAI_MODEL,
        "instructions": instructions,
        "input": [
            {
                "role": "user",
                "content": (
                    "Return a JSON object matching this shape exactly: "
                    f"{json.dumps(schema_hint, ensure_ascii=True)}\n"
                    f"User request: {user_text}"
                ),
            }
        ],
        "text": {"format": {"type": "json_object"}},
    }
    request_id = str(uuid.uuid4())
    req = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {OPENAI_API_KEY}",
            "Content-Type": "application/json",
            "X-Client-Request-Id": request_id,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenAI API error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"OpenAI network error: {exc.reason}") from exc

    text = extract_response_text(payload)
    if not text:
        raise RuntimeError("OpenAI returned no text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"OpenAI returned invalid JSON: {text}") from exc


def command_label(update: Update) -> str:
    text = update.effective_message.text if update.effective_message else ""
    if text and text.startswith("/"):
        return text.splitlines()[0].split()[0]
    if update.effective_message and update.effective_message.document:
        return "document_upload"
    return "message"


def audit_event(update: Update, status: str, detail: str, command: str) -> None:
    chat = update.effective_chat
    user = update.effective_user
    record = {
        "ts": int(time.time()),
        "status": status,
        "detail": detail,
        "command": command,
        "chat_id": chat.id if chat else None,
        "chat_type": chat.type if chat else None,
        "user_id": user.id if user else None,
        "username": user.username if user else None,
    }
    AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=True) + "\n")


def shorten(text: str, limit: int = 3900) -> str:
    return text if len(text) <= limit else f"{text[:limit]}\n...truncated..."


def format_dir_entry(path: Path) -> str:
    stat = path.stat()
    suffix = "/" if path.is_dir() else ""
    return f"{path.name}{suffix}\t{stat.st_size} bytes"


def build_tree(base: Path, depth: int, prefix: str = "") -> list[str]:
    if depth < 0:
        return []
    lines: list[str] = []
    entries = sorted(base.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
    for index, entry in enumerate(entries):
        connector = "└── " if index == len(entries) - 1 else "├── "
        lines.append(f"{prefix}{connector}{entry.name}{'/' if entry.is_dir() else ''}")
        if entry.is_dir() and depth > 0:
            child_prefix = f"{prefix}{'    ' if index == len(entries) - 1 else '│   '}"
            lines.extend(build_tree(entry, depth - 1, child_prefix))
    return lines


def parse_mac_bytes(mac_address: str) -> bytes:
    cleaned = mac_address.replace("-", "").replace(":", "").strip()
    if len(cleaned) != 12:
        raise ValueError("invalid MAC address")
    return bytes.fromhex(cleaned)


def send_magic_packet(mac_address: str, broadcast_ip: str, port: int) -> None:
    mac = parse_mac_bytes(mac_address)
    payload = b"\xff" * 6 + mac * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(payload, (broadcast_ip, port))


async def send_long_text(update: Update, text: str) -> None:
    chunk_size = 3900
    for start in range(0, len(text), chunk_size):
        await update.effective_message.reply_text(text[start : start + chunk_size])


def command_args(context: ContextTypes.DEFAULT_TYPE) -> str:
    return " ".join(context.args).strip()


@require_auth
async def upload_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not require_allowed(update):
        await update.effective_message.reply_text("unauthorized")
        return
    document = update.effective_message.document
    if not document:
        return
    relative_dir = (update.effective_message.caption or ".").strip()
    target_dir = resolve_control_path(relative_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / document.file_name
    file = await context.bot.get_file(document.file_id)
    await file.download_to_drive(custom_path=str(target_path))
    await update.effective_message.reply_text(
        f"uploaded to {target_path.relative_to(CONTROL_ROOT)}"
    )
    audit_event(update, "ok", str(target_path.relative_to(CONTROL_ROOT)), "document_upload")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    LOGGER.exception("Unhandled error", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        audit_event(update, "error", type(context.error).__name__, command_label(update))
        await update.effective_message.reply_text("request failed")


def run_open_command(*args: str) -> None:
    subprocess.run(["open", *args], check=True)


def run_pkill_exact(process_name: str) -> bool:
    result = subprocess.run(["pkill", "-x", process_name], check=False)
    return result.returncode == 0


def run_exec_alias(alias: str) -> subprocess.CompletedProcess[str]:
    argv = EXEC_ALLOWLIST[alias]
    return subprocess.run(argv, check=True, capture_output=True, text=True)


def read_text_file(target: Path) -> str:
    if target.stat().st_size > MAX_TEXT_FILE_SIZE:
        raise ValueError("file too large for text read")
    return target.read_text(encoding="utf-8")


def execute_ai_action(action: dict) -> str:
    action_type = str(action.get("type", "")).strip()
    if not action_type or action_type == "reply":
        return ""

    if action_type == "pwd":
        return str(CONTROL_ROOT)

    if action_type == "ls":
        target = resolve_control_path(action.get("path") or ".")
        if not target.exists():
            return "not found"
        if target.is_file():
            return format_dir_entry(target)
        entries = [
            format_dir_entry(entry)
            for entry in sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
        ]
        return "\n".join(entries) if entries else "(empty)"

    if action_type == "tree":
        target = resolve_control_path(action.get("path") or ".")
        depth = min(int(action.get("depth", MAX_TREE_DEPTH)), 8)
        if not target.exists() or not target.is_dir():
            return "directory not found"
        return "\n".join([f"{target.name}/"] + build_tree(target, depth))

    if action_type == "cat":
        target = resolve_control_path(action.get("path"))
        if not target.exists() or not target.is_file():
            return "file not found"
        return read_text_file(target) or "(empty)"

    if action_type == "open":
        target_kind = str(action.get("target_kind", "")).strip()
        target_value = str(action.get("target", "")).strip()
        if target_kind == "path":
            target = resolve_control_path(target_value)
            if not target.exists():
                return "path not found"
            run_open_command(str(target))
            return f"opened {target.relative_to(CONTROL_ROOT)}"
        if target_kind == "app" and target_value:
            run_open_command("-a", target_value)
            return f"opened app {target_value}"
        raise ValueError("invalid open action")

    if action_type == "pkill":
        process_name = str(action.get("process_name", "")).strip()
        if process_name not in ALLOWED_PROCESS_NAMES:
            raise ValueError("process not allowed")
        return f"stopped {process_name}" if run_pkill_exact(process_name) else f"{process_name} not running"

    if action_type == "exec":
        alias = str(action.get("alias", "")).strip()
        if alias not in EXEC_ALLOWLIST:
            raise ValueError("alias not allowed")
        result = run_exec_alias(alias)
        return (result.stdout or result.stderr or "(no output)").strip()

    if action_type == "mkdir":
        target = resolve_control_path(action.get("path"))
        target.mkdir(parents=True, exist_ok=True)
        return f"created {target.relative_to(CONTROL_ROOT)}"

    if action_type == "write":
        target = resolve_control_path(action.get("path"))
        body = str(action.get("content", ""))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        return f"wrote {target.relative_to(CONTROL_ROOT)} ({len(body)} chars)"

    if action_type == "append":
        target = resolve_control_path(action.get("path"))
        body = str(action.get("content", ""))
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(body)
        return f"appended {target.relative_to(CONTROL_ROOT)} ({len(body)} chars)"

    if action_type == "rm":
        target = resolve_control_path(action.get("path"))
        if not target.exists():
            return "not found"
        if target.is_dir():
            target.rmdir()
        else:
            target.unlink()
        return f"removed {target.relative_to(CONTROL_ROOT)}"

    if action_type == "mv":
        src = resolve_control_path(action.get("src"))
        dst = resolve_control_path(action.get("dst"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        return f"moved {src.relative_to(CONTROL_ROOT)} -> {dst.relative_to(CONTROL_ROOT)}"

    if action_type == "wake":
        if not WAKE_MAC_ADDRESS:
            return "WAKE_MAC_ADDRESS is not configured"
        send_magic_packet(WAKE_MAC_ADDRESS, WAKE_BROADCAST_IP, WAKE_PORT)
        return "magic packet sent"

    raise ValueError(f"unsupported action type: {action_type}")


@guard_chat
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "\n".join(
            [
                "Commands:",
                "/pwd",
                "/ls [path]",
                "/tree [path] [depth]",
                "/cat <file>",
                "/get <file>",
                "/open <AppName | relative_path>",
                "/pkill <process_name>",
                "/exec <alias>",
                "/auth <code_or_password>",
                "/mkdir <dir>",
                "/write <file>\\n<content>",
                "/append <file>\\n<content>",
                "Upload document with caption = target dir",
                "/rm <path>",
                "/mv <src> <dst>",
                "/logout",
                "/wakeinfo",
                "Plain text messages -> OpenAI planner",
                "",
                f"CONTROL_ROOT={CONTROL_ROOT}",
            ]
        )
    )


@guard_chat
async def pwd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(str(CONTROL_ROOT))
    audit_event(update, "ok", str(CONTROL_ROOT), "/pwd")


@guard_chat
async def auth(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not has_auth_method():
        await update.effective_message.reply_text("No auth method is configured")
        return
    supplied = command_args(context)
    if not supplied:
        await update.effective_message.reply_text("usage: /auth <code_or_password>")
        audit_event(update, "rejected", "missing_token", "/auth")
        return
    auth_method = verify_auth_token(supplied)
    if not auth_method:
        await update.effective_message.reply_text("invalid code")
        audit_event(update, "rejected", "invalid_token", "/auth")
        return
    grant_auth(update.effective_chat.id)
    await update.effective_message.reply_text(f"authorized for {AUTH_TTL_SECONDS} seconds")
    audit_event(update, "ok", f"{auth_method}:ttl={AUTH_TTL_SECONDS}", "/auth")


@guard_chat
async def logout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    AUTH_SESSIONS.pop(update.effective_chat.id, None)
    await update.effective_message.reply_text("authorization cleared")
    audit_event(update, "ok", "cleared", "/logout")


@guard_chat
async def ls(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    target = resolve_control_path(command_args(context) or ".")
    if not target.exists():
        await update.effective_message.reply_text("not found")
        return
    if target.is_file():
        await update.effective_message.reply_text(format_dir_entry(target))
        return
    entries = [format_dir_entry(entry) for entry in sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))]
    body = "\n".join(entries) if entries else "(empty)"
    await send_long_text(update, shorten(body))
    audit_event(update, "ok", str(target), "/ls")


@guard_chat
async def tree(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    raw = command_args(context)
    parts = shlex.split(raw) if raw else []
    depth = MAX_TREE_DEPTH
    if parts and parts[-1].isdigit():
        depth = min(int(parts.pop()), 8)
    target = resolve_control_path(parts[0] if parts else ".")
    if not target.exists() or not target.is_dir():
        await update.effective_message.reply_text("directory not found")
        return
    lines = [f"{target.name}/"] + build_tree(target, depth)
    await send_long_text(update, shorten("\n".join(lines)))
    audit_event(update, "ok", f"{target} depth={depth}", "/tree")


@guard_chat
async def cat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    target = resolve_control_path(command_args(context))
    if not target.exists() or not target.is_file():
        await update.effective_message.reply_text("file not found")
        return
    if target.stat().st_size > MAX_TEXT_FILE_SIZE:
        await update.effective_message.reply_text("file too large for /cat, use /get")
        return
    content = target.read_text(encoding="utf-8")
    await send_long_text(update, content or "(empty)")
    audit_event(update, "ok", str(target), "/cat")


@guard_chat
async def get(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    target = resolve_control_path(command_args(context))
    if not target.exists() or not target.is_file():
        await update.effective_message.reply_text("file not found")
        return
    await update.effective_chat.send_action(ChatAction.UPLOAD_DOCUMENT)
    with target.open("rb") as handle:
        await update.effective_message.reply_document(document=handle, filename=target.name)
    audit_event(update, "ok", str(target), "/get")


@guard_chat
@require_auth
async def open_target(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    raw = command_args(context)
    if not raw:
        await update.effective_message.reply_text("usage: /open <AppName | relative_path>")
        return

    try:
        parts = shlex.split(raw)
    except ValueError:
        sanitized = raw.replace('"', "").replace("'", "")
        parts = sanitized.split()
    if parts[:1] == ["-a"]:
        parts = parts[1:]
    normalized = " ".join(parts).strip() if parts else raw.strip()
    normalized = normalized.strip("'\" ")
    if not normalized:
        await update.effective_message.reply_text("usage: /open <AppName | relative_path>")
        return

    try:
        target = resolve_control_path(normalized)
    except Exception:
        target = None

    if target and target.exists():
        await asyncio.to_thread(run_open_command, str(target))
        await update.effective_message.reply_text(
            f"opened {target.relative_to(CONTROL_ROOT)}"
        )
        audit_event(update, "ok", str(target.relative_to(CONTROL_ROOT)), "/open")
        return

    await asyncio.to_thread(run_open_command, "-a", normalized)
    await update.effective_message.reply_text(f"opened app {normalized}")
    audit_event(update, "ok", normalized, "/open")


@guard_chat
@require_auth
async def exec_alias(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    alias = command_args(context).strip()
    if not alias:
        await update.effective_message.reply_text("usage: /exec <alias>")
        audit_event(update, "rejected", "missing_alias", "/exec")
        return
    if alias not in EXEC_ALLOWLIST:
        allowed = ", ".join(sorted(EXEC_ALLOWLIST)) or "(none configured)"
        await update.effective_message.reply_text(f"alias not allowed; allowed: {allowed}")
        audit_event(update, "rejected", f"alias={alias}", "/exec")
        return
    result = await asyncio.to_thread(run_exec_alias, alias)
    output = (result.stdout or result.stderr or "(no output)").strip()
    await send_long_text(update, shorten(output))
    audit_event(update, "ok", alias, "/exec")


@guard_chat
@require_auth
@require_ai_backend
async def ai_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_text = (update.effective_message.text or "").strip()
    if not user_text:
        return

    await update.effective_chat.send_action(ChatAction.TYPING)
    if AI_BACKEND == "codex_cli":
        try:
            result = await asyncio.to_thread(run_codex_cli, user_text)
        except Exception as exc:
            audit_event(update, "error", f"codex_cli:{type(exc).__name__}", "ai_message")
            await update.effective_message.reply_text(f"codex failed: {exc}")
            return
        audit_event(update, "ok", "backend=codex_cli", "ai_message")
        await send_long_text(update, shorten(result, 12000))
        return

    try:
        plan = await asyncio.to_thread(plan_with_openai, user_text)
    except Exception as exc:
        audit_event(update, "error", f"planner:{type(exc).__name__}", "ai_message")
        await update.effective_message.reply_text(f"planner failed: {exc}")
        return

    reply_parts: list[str] = []
    reply_text = str(plan.get("reply", "")).strip()
    if reply_text:
        reply_parts.append(reply_text)

    actions = plan.get("actions", [])
    if not isinstance(actions, list):
        audit_event(update, "rejected", "invalid_plan_actions", "ai_message")
        await update.effective_message.reply_text("planner returned invalid actions")
        return

    action_results: list[str] = []
    for action in actions[:OPENAI_MAX_ACTIONS]:
        try:
            result = await asyncio.to_thread(execute_ai_action, action)
            if result:
                action_type = str(action.get("type", "action"))
                action_results.append(f"[{action_type}] {result}")
        except Exception as exc:
            action_type = str(action.get("type", "action"))
            action_results.append(f"[{action_type}] failed: {exc}")

    if action_results:
        reply_parts.append("\n".join(action_results))

    final_text = "\n\n".join(part for part in reply_parts if part).strip() or "done"
    audit_event(update, "ok", f"backend=openai_api actions={len(actions[:OPENAI_MAX_ACTIONS])}", "ai_message")
    await send_long_text(update, shorten(final_text, 12000))


@guard_chat
@require_auth
async def pkill_process(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    process_name = command_args(context).strip().strip("'\"")
    if not process_name:
        await update.effective_message.reply_text("usage: /pkill <process_name>")
        return
    if process_name not in ALLOWED_PROCESS_NAMES:
        allowed = ", ".join(sorted(ALLOWED_PROCESS_NAMES)) or "(none configured)"
        await update.effective_message.reply_text(f"process not allowed; allowed: {allowed}")
        audit_event(update, "rejected", process_name, "/pkill")
        return
    killed = await asyncio.to_thread(run_pkill_exact, process_name)
    if killed:
        await update.effective_message.reply_text(f"stopped {process_name}")
        audit_event(update, "ok", process_name, "/pkill")
        return
    await update.effective_message.reply_text(f"{process_name} not running")
    audit_event(update, "ok", f"{process_name}:not_running", "/pkill")


def split_path_and_body(text: str) -> tuple[str, str]:
    header, sep, body = text.partition("\n")
    if not sep:
        raise ValueError("expected first line as path and remaining lines as content")
    return header.strip(), body


@guard_chat
@require_auth
async def mkdir(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    target = resolve_control_path(command_args(context))
    target.mkdir(parents=True, exist_ok=True)
    await update.effective_message.reply_text(f"created {target.relative_to(CONTROL_ROOT)}")
    audit_event(update, "ok", str(target.relative_to(CONTROL_ROOT)), "/mkdir")


@guard_chat
@require_auth
async def write(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    raw = update.effective_message.text.removeprefix("/write").strip()
    relative_path, body = split_path_and_body(raw)
    target = resolve_control_path(relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    await update.effective_message.reply_text(f"wrote {target.relative_to(CONTROL_ROOT)} ({len(body)} chars)")
    audit_event(update, "ok", str(target.relative_to(CONTROL_ROOT)), "/write")


@guard_chat
@require_auth
async def append(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    raw = update.effective_message.text.removeprefix("/append").strip()
    relative_path, body = split_path_and_body(raw)
    target = resolve_control_path(relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(body)
    await update.effective_message.reply_text(f"appended {target.relative_to(CONTROL_ROOT)} ({len(body)} chars)")
    audit_event(update, "ok", str(target.relative_to(CONTROL_ROOT)), "/append")


@guard_chat
@require_auth
async def rm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    target = resolve_control_path(command_args(context))
    if not target.exists():
        await update.effective_message.reply_text("not found")
        return
    if target.is_dir():
        target.rmdir()
    else:
        target.unlink()
    await update.effective_message.reply_text(f"removed {target.relative_to(CONTROL_ROOT)}")
    audit_event(update, "ok", str(target.relative_to(CONTROL_ROOT)), "/rm")


@guard_chat
@require_auth
async def mv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) != 2:
        await update.effective_message.reply_text("usage: /mv <src> <dst>")
        return
    src = resolve_control_path(context.args[0])
    dst = resolve_control_path(context.args[1])
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    await update.effective_message.reply_text(
        f"moved {src.relative_to(CONTROL_ROOT)} -> {dst.relative_to(CONTROL_ROOT)}"
    )
    audit_event(update, "ok", f"{src.relative_to(CONTROL_ROOT)}->{dst.relative_to(CONTROL_ROOT)}", "/mv")


@guard_chat
async def wakeinfo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lines = [
        "Sleeping Mac cannot receive Telegram messages directly.",
        "Use Wake on LAN from another always-on device.",
        f"Configured MAC: {WAKE_MAC_ADDRESS or '(unset)'}",
        f"Broadcast: {WAKE_BROADCAST_IP}:{WAKE_PORT}",
        "",
        "macOS setup:",
        "sudo pmset -a womp 1",
        "System Settings -> Battery -> Wake for network access",
    ]
    await update.effective_message.reply_text("\n".join(lines))
    audit_event(update, "ok", "shown", "/wakeinfo")


@guard_chat
@require_auth
async def wake(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not WAKE_MAC_ADDRESS:
        await update.effective_message.reply_text("WAKE_MAC_ADDRESS is not configured")
        audit_event(update, "rejected", "wake_mac_missing", "/wake")
        return
    await asyncio.to_thread(send_magic_packet, WAKE_MAC_ADDRESS, WAKE_BROADCAST_IP, WAKE_PORT)
    await update.effective_message.reply_text("magic packet sent")
    audit_event(update, "ok", WAKE_BROADCAST_IP, "/wake")


@guard_chat
async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("unknown command")
    audit_event(update, "rejected", "unknown_command", command_label(update))


def register_handlers(application: Application) -> None:
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", start))
    application.add_handler(CommandHandler("auth", auth))
    application.add_handler(CommandHandler("logout", logout))
    application.add_handler(CommandHandler("pwd", pwd))
    application.add_handler(CommandHandler("ls", ls))
    application.add_handler(CommandHandler("tree", tree))
    application.add_handler(CommandHandler("cat", cat))
    application.add_handler(CommandHandler("get", get))
    application.add_handler(CommandHandler("open", open_target))
    application.add_handler(CommandHandler("pkill", pkill_process))
    application.add_handler(CommandHandler("exec", exec_alias))
    application.add_handler(CommandHandler("mkdir", mkdir))
    application.add_handler(CommandHandler("write", write))
    application.add_handler(CommandHandler("append", append))
    application.add_handler(CommandHandler("rm", rm))
    application.add_handler(CommandHandler("mv", mv))
    application.add_handler(CommandHandler("wakeinfo", wakeinfo))
    application.add_handler(CommandHandler("wake", wake))
    application.add_handler(MessageHandler(filters.Document.ALL, upload_document))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, ai_message))
    application.add_handler(MessageHandler(filters.COMMAND, unknown))
    application.add_error_handler(error_handler)


def main() -> None:
    reload_config()
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required")
    CONTROL_ROOT.mkdir(parents=True, exist_ok=True)
    application = Application.builder().token(TOKEN).build()
    register_handlers(application)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
