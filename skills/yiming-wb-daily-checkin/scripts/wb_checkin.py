#!/usr/bin/env python3
"""WorkBuddy daily check-in CLI (macOS).

Connects to the local WorkBuddy desktop app's wbipc unix domain socket
(authenticated via HMAC-SHA256 using ~/.workbuddy/wbipc/endpoint.json) to check
and claim daily check-in credits idempotently, while keeping a local verifiable
receipt ledger and optional macOS LaunchAgent scheduling.

Zero third-party dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import platform
import plistlib
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_ENDPOINT_JSON = Path.home() / ".workbuddy" / "wbipc" / "endpoint.json"
DEFAULT_MAIN_LOG = Path.home() / ".workbuddy" / "logs" / "main.log"
DEFAULT_STATE_DIR = Path.home() / ".local" / "state" / "wb-daily-checkin"
DEFAULT_STATUS_PATH = "/v2/billing/meter/checkin-activity-status"
DEFAULT_CLAIM_PATH = "/v2/billing/meter/daily-checkin"
LAUNCH_AGENT_LABEL = "com.nishu.wb-daily-checkin"
LAUNCH_AGENT_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCH_AGENT_LABEL}.plist"
APP_CANDIDATES = [
    Path("/Applications/WorkBuddy.app"),
    Path.home() / "Applications" / "WorkBuddy.app",
]


class CheckinError(RuntimeError):
    """Structured operational error whose detail is always ticket-redacted."""

    def __init__(self, message: str, detail: Any = None, exit_code: int = 1):
        super().__init__(message)
        self.message = message
        self.detail = detail
        self.exit_code = exit_code


def _now_local() -> dt.datetime:
    return dt.datetime.now().astimezone()


def _today_str() -> str:
    return _now_local().strftime("%Y-%m-%d")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _redact(value: Any, secrets: list[str]) -> Any:
    """Recursively scrub secret keys and token values from any output structure."""
    active = [s for s in secrets if s and len(s) >= 6]
    if isinstance(value, str):
        out = value
        for secret in active:
            out = out.replace(secret, "[REDACTED]")
        return out
    if isinstance(value, list):
        return [_redact(item, active) for item in value]
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in {"ticket", "authorization", "token", "bearer"}:
                redacted[k] = "[REDACTED]"
            else:
                redacted[k] = _redact(v, active)
        return redacted
    return value


def _emit(payload: dict[str, Any], *, pretty: bool = False, secrets: list[str] | None = None) -> None:
    safe = _redact(payload, secrets or [])
    if pretty:
        print(json.dumps(safe, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(safe, ensure_ascii=False))


def _resolve_endpoint_json(override: str | None = None) -> Path:
    raw = override or os.environ.get("WB_CHECKIN_ENDPOINT_JSON")
    return Path(raw).expanduser() if raw else DEFAULT_ENDPOINT_JSON


def _resolve_state_dir(override: str | None = None) -> Path:
    raw = override or os.environ.get("WB_CHECKIN_STATE_DIR")
    return Path(raw).expanduser() if raw else DEFAULT_STATE_DIR


def _resolve_api_paths(status_override: str | None, claim_override: str | None) -> tuple[str, str]:
    status_path = status_override or os.environ.get("WB_CHECKIN_STATUS_PATH") or DEFAULT_STATUS_PATH
    claim_path = claim_override or os.environ.get("WB_CHECKIN_CLAIM_PATH") or DEFAULT_CLAIM_PATH
    return status_path, claim_path


def _is_workbuddy_installed() -> str | None:
    for candidate in APP_CANDIDATES:
        if candidate.exists():
            return str(candidate)
    return None


def _is_workbuddy_running() -> bool:
    if platform.system() != "Darwin":
        return False
    proc = subprocess.run(["pgrep", "-x", "WorkBuddy"], capture_output=True, text=True)
    if proc.returncode == 0:
        return True
    proc2 = subprocess.run(["pgrep", "-f", "WorkBuddy.app/Contents/MacOS/"], capture_output=True, text=True)
    return proc2.returncode == 0


def _launch_workbuddy_background(endpoint_json: Path, wait_seconds: int) -> bool:
    """Explicitly opt-in launch of WorkBuddy in background without stealing focus."""
    if platform.system() != "Darwin":
        return False
    subprocess.run(["open", "-gj", "-a", "WorkBuddy"], capture_output=True, text=True)
    deadline = time.monotonic() + max(1, wait_seconds)
    while time.monotonic() < deadline:
        if endpoint_json.is_file():
            try:
                with endpoint_json.open("r", encoding="utf-8") as fh:
                    ep = json.load(fh)
                sock_path = ep.get("endpoint")
                if sock_path and Path(sock_path).exists():
                    return True
            except Exception:
                pass
        time.sleep(0.5)
    return False


class WbIpc:
    """Minimal context-managed client for WorkBuddy's local wbipc unix socket."""

    def __init__(self, endpoint_json: Path, timeout: float = 30.0):
        self.endpoint_json = endpoint_json
        self.timeout = timeout
        self.endpoint = ""
        self.ticket = ""
        self.channel = ""
        self._buf = b""
        self._seq = 0
        self._sock: socket.socket | None = None

    def __enter__(self) -> "WbIpc":
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None

    def connect(self) -> None:
        if not self.endpoint_json.is_file():
            raise CheckinError("wbipc endpoint.json 不存在，WorkBuddy 桌面端可能未运行")
        try:
            with self.endpoint_json.open("r", encoding="utf-8") as fh:
                ep = json.load(fh)
            self.endpoint = str(ep["endpoint"])
            self.ticket = str(ep["ticket"])
        except Exception as exc:
            raise CheckinError("读取 wbipc endpoint.json 失败", str(exc)) from exc

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            sock.connect(self.endpoint)
        except Exception as exc:
            sock.close()
            raise CheckinError("无法连接 WorkBuddy 本地通讯通道（App 可能未运行或刚重启）", str(exc)) from exc
        self._sock = sock
        try:
            self._handshake()
        except Exception:
            self.close()
            raise

    def _proof(self, role: str, cnonce: str, snonce: str) -> str:
        prefix = "wbipc-s" if role == "server" else "wbipc-c"
        transcript = b""
        for part in (prefix, "1", self.endpoint, cnonce, snonce):
            encoded = part.encode("utf-8")
            transcript += len(encoded).to_bytes(4, "big") + encoded
        digest = hmac.new(self.ticket.encode("utf-8"), transcript, hashlib.sha256).digest()
        return _b64url(digest)

    def _recv(self) -> dict[str, Any]:
        assert self._sock is not None
        while b"\n" not in self._buf:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise CheckinError("WorkBuddy 本地通讯连接已关闭")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        try:
            return json.loads(line.decode("utf-8"))
        except Exception as exc:
            raise CheckinError("解析 wbipc 响应失败", str(exc)) from exc

    def _send(self, payload: dict[str, Any]) -> None:
        assert self._sock is not None
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8") + b"\n"
        self._sock.sendall(raw)

    def _next_id(self, prefix: str = "r") -> str:
        self._seq += 1
        return f"{prefix}{self._seq}"

    def _handshake(self) -> None:
        cnonce = _b64url(os.urandom(16))
        tid = hashlib.sha256(self.ticket.encode("utf-8")).hexdigest()[:16]
        self._send(
            {
                "type": "session_hello",
                "protocol_min": 1,
                "protocol_max": 1,
                "client_nonce": cnonce,
                "ticket_id": tid,
                "client": {"kind": "script", "id": "wb-daily-checkin", "version": "2.0"},
            }
        )
        chal = self._recv()
        if chal.get("type") != "session_challenge" or "server_nonce" not in chal:
            raise CheckinError("wbipc 握手失败，建议重启 WorkBuddy 后重试", chal)

        self._send(
            {
                "type": "session_prove",
                "client_proof": self._proof("client", cnonce, str(chal["server_nonce"])),
            }
        )
        ack = self._recv()
        if ack.get("type") != "session_hello_ack":
            raise CheckinError("wbipc 鉴权失败，建议重启 WorkBuddy 后重试", ack)

        pipe_resp = self._rpc("broker/GetPipe", {"pipe": "wb.request"}, prefix="g")
        if "result" not in pipe_resp or "channel" not in pipe_resp["result"]:
            raise CheckinError("获取 wb.request 请求管道失败", pipe_resp)
        self.channel = str(pipe_resp["result"]["channel"])

    def _rpc(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        mode: str | None = None,
        prefix: str = "r",
    ) -> dict[str, Any]:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": self._next_id(prefix), "method": method}
        if params is not None:
            msg["params"] = params
        if mode is not None:
            msg["mode"] = mode
        self._send(msg)
        return self._recv()

    def post(self, path: str, body: bytes = b"{}") -> dict[str, Any]:
        resp = self._rpc(
            f"{self.channel}/http.fetch",
            {
                "method": "POST",
                "path": path,
                "headers": {"content-type": "application/json"},
                "body_b64": base64.b64encode(body).decode("ascii"),
            },
            mode="call",
        )
        if "result" not in resp:
            raise CheckinError(f"http.fetch 调用失败: {path}", resp)
        res = resp["result"]
        raw = base64.b64decode(res.get("body_b64", "")).decode("utf-8", errors="replace")
        status_code = res.get("status")
        if status_code != 200:
            hint = "接口路径可能随新版变更，可运行 `doctor --probe-log` 探测新路径" if status_code == 404 else None
            detail: Any = {"body": raw[:300]}
            if hint:
                detail["hint"] = hint
            raise CheckinError(f"HTTP {status_code}: {path}", detail)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CheckinError(f"接口响应不是合法 JSON: {path}", raw[:200]) from exc


def _append_ledger(state_dir: Path, record: dict[str, Any]) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = state_dir / "history.jsonl"
    entry = {
        "timestamp": _now_local().isoformat(timespec="seconds"),
        "date": _today_str(),
        **record,
    }
    with ledger_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return ledger_path


def _read_ledger(state_dir: Path) -> list[dict[str, Any]]:
    ledger_path = state_dir / "history.jsonl"
    if not ledger_path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    with ledger_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    entries.append(obj)
            except json.JSONDecodeError:
                continue
    return entries


def _probe_main_log_paths(log_path: Path) -> list[str]:
    """Read-only scan of WorkBuddy main.log for candidate checkin API paths."""
    if not log_path.is_file():
        return []
    pattern = re.compile(r"/v\d+/[A-Za-z0-9_./-]*check[-_]?in[A-Za-z0-9_./-]*", re.IGNORECASE)
    found: list[str] = []
    seen: set[str] = set()
    try:
        size = log_path.stat().st_size
        with log_path.open("rb") as fh:
            if size > 2 * 1024 * 1024:
                fh.seek(size - 2 * 1024 * 1024)
            text = fh.read().decode("utf-8", errors="ignore")
        for match in pattern.findall(text):
            if match not in seen:
                seen.add(match)
                found.append(match)
    except Exception:
        return []
    return found[:20]


def _build_launch_agent_plist(
    *,
    script_path: Path,
    python_path: str,
    hour: int,
    minute: int,
    state_dir: Path,
    auto_launch: bool,
) -> dict[str, Any]:
    program_args = [python_path, "-B", str(script_path), "run", "--state-dir", str(state_dir)]
    if auto_launch:
        program_args.append("--auto-launch")
    return {
        "Label": LAUNCH_AGENT_LABEL,
        "ProgramArguments": program_args,
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "StandardOutPath": str(state_dir / "launchd.stdout.log"),
        "StandardErrorPath": str(state_dir / "launchd.stderr.log"),
        "RunAtLoad": False,
        "ProcessType": "Background",
    }


def _launchd_loaded_status() -> bool:
    if platform.system() != "Darwin":
        return False
    uid = os.getuid()
    proc = subprocess.run(
        ["launchctl", "print", f"gui/{uid}/{LAUNCH_AGENT_LABEL}"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def cmd_run_or_status(args: argparse.Namespace, *, mode: str) -> int:
    endpoint_json = _resolve_endpoint_json(args.endpoint_json)
    state_dir = _resolve_state_dir(args.state_dir)
    status_path, claim_path = _resolve_api_paths(args.status_path, args.claim_path)
    secrets: list[str] = []

    if mode == "run" and getattr(args, "auto_launch", False) and not endpoint_json.is_file():
        _launch_workbuddy_background(endpoint_json, getattr(args, "wait_seconds", 20))

    wb = WbIpc(endpoint_json, timeout=args.timeout)
    try:
        with wb:
            if wb.ticket:
                secrets.append(wb.ticket)
            st = wb.post(status_path)
            if st.get("code") != 0:
                raise CheckinError("查询签到状态失败（WorkBuddy 登录态可能已失效）", st)

            data = st.get("data") or {}
            status_info = {
                "streak_days": data.get("streak_days"),
                "today_credit": data.get("today_credit"),
                "today_checked_in": data.get("today_checked_in"),
            }

            if not data.get("active"):
                res = {
                    "ok": True,
                    "action": "skip",
                    "reason": "签到活动当前未开启",
                    "date": _today_str(),
                }
                if mode == "run" and not args.no_log:
                    _append_ledger(state_dir, res)
                _emit(res, pretty=args.pretty, secrets=secrets)
                return 2

            if mode == "status":
                res = {
                    "ok": True,
                    "action": "status",
                    "date": _today_str(),
                    **status_info,
                }
                _emit(res, pretty=args.pretty, secrets=secrets)
                return 0

            if data.get("today_checked_in"):
                res = {
                    "ok": True,
                    "action": "already_checked_in",
                    "date": _today_str(),
                    **status_info,
                }
                if not args.no_log:
                    _append_ledger(state_dir, res)
                _emit(res, pretty=args.pretty, secrets=secrets)
                return 0

            cl = wb.post(claim_path)
            if cl.get("code") == 0:
                d = cl.get("data") or {}
                res = {
                    "ok": True,
                    "action": "claimed",
                    "date": _today_str(),
                    "credit": d.get("credit"),
                    "streak_days": d.get("streak_days"),
                    "is_streak_day": d.get("is_streak_day"),
                }
                if not args.no_log:
                    _append_ledger(state_dir, res)
                _emit(res, pretty=args.pretty, secrets=secrets)
                return 0

            res = {
                "ok": True,
                "action": "claim_rejected",
                "date": _today_str(),
                "code": cl.get("code"),
                "msg": cl.get("msg"),
                **status_info,
            }
            if not args.no_log:
                _append_ledger(state_dir, res)
            _emit(res, pretty=args.pretty, secrets=secrets)
            return 2

    except CheckinError as exc:
        if wb.ticket and wb.ticket not in secrets:
            secrets.append(wb.ticket)
        err_payload: dict[str, Any] = {
            "ok": False,
            "action": "error",
            "date": _today_str(),
            "error": exc.message,
        }
        if exc.detail is not None:
            err_payload["detail"] = exc.detail
        if mode == "run" and not args.no_log:
            _append_ledger(state_dir, _redact(err_payload, secrets))
        _emit(err_payload, pretty=args.pretty, secrets=secrets)
        return exc.exit_code


def cmd_doctor(args: argparse.Namespace) -> int:
    endpoint_json = _resolve_endpoint_json(args.endpoint_json)
    state_dir = _resolve_state_dir(args.state_dir)
    status_path, claim_path = _resolve_api_paths(args.status_path, args.claim_path)
    secrets: list[str] = []

    is_macos = platform.system() == "Darwin"
    app_path = _is_workbuddy_installed()
    running = _is_workbuddy_running()
    ep_exists = endpoint_json.is_file()
    ipc_ok = False
    api_status: dict[str, Any] | None = None
    ipc_error: str | None = None

    if ep_exists:
        wb_doc = WbIpc(endpoint_json, timeout=args.timeout)
        try:
            with wb_doc:
                if wb_doc.ticket:
                    secrets.append(wb_doc.ticket)
                ipc_ok = True
                st = wb_doc.post(status_path)
                if st.get("code") == 0:
                    d = st.get("data") or {}
                    api_status = {
                        "active": d.get("active"),
                        "today_checked_in": d.get("today_checked_in"),
                        "today_credit": d.get("today_credit"),
                        "streak_days": d.get("streak_days"),
                    }
                else:
                    ipc_error = f"状态接口返回异常 code={st.get('code')}"
        except CheckinError as exc:
            if wb_doc.ticket and wb_doc.ticket not in secrets:
                secrets.append(wb_doc.ticket)
            ipc_error = exc.message

    entries = _read_ledger(state_dir)
    last_receipt = entries[-1] if entries else None

    checks = {
        "macos": is_macos,
        "workbuddy_installed": bool(app_path),
        "workbuddy_app_path": app_path,
        "workbuddy_running": running,
        "endpoint_json_exists": ep_exists,
        "ipc_handshake_ok": ipc_ok,
        "status_api_ok": api_status is not None,
        "launchd_plist_exists": LAUNCH_AGENT_PLIST.is_file(),
        "launchd_loaded": _launchd_loaded_status(),
    }

    ready = bool(ep_exists and ipc_ok and api_status is not None)
    payload: dict[str, Any] = {
        "ok": True,
        "action": "doctor",
        "ready": ready,
        "date": _today_str(),
        "api_paths": {"status": status_path, "claim": claim_path},
        "checks": checks,
        "api_status": api_status,
        "ipc_error": ipc_error,
        "ledger_path": str(state_dir / "history.jsonl"),
        "ledger_count": len(entries),
        "last_receipt": last_receipt,
    }
    if args.probe_log:
        log_path = Path(args.log_path).expanduser() if args.log_path else DEFAULT_MAIN_LOG
        payload["log_probe"] = {
            "log_path": str(log_path),
            "exists": log_path.is_file(),
            "candidate_paths": _probe_main_log_paths(log_path),
        }

    _emit(payload, pretty=args.pretty, secrets=secrets)
    return 0 if ready else 2


def cmd_history(args: argparse.Namespace) -> int:
    state_dir = _resolve_state_dir(args.state_dir)
    days = max(1, min(90, args.days))
    entries = _read_ledger(state_dir)

    by_date: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        day = str(entry.get("date") or "")
        if day:
            by_date.setdefault(day, []).append(entry)

    today = _now_local().date()
    priority = {"claimed": 5, "already_checked_in": 4, "skip": 3, "claim_rejected": 2, "error": 1}
    daily: list[dict[str, Any]] = []
    verified_days = 0
    missing_days = 0
    error_days = 0

    for offset in range(days - 1, -1, -1):
        day_str = (today - dt.timedelta(days=offset)).strftime("%Y-%m-%d")
        day_entries = by_date.get(day_str, [])
        if not day_entries:
            missing_days += 1
            daily.append({"date": day_str, "status": "missing", "attempts": 0, "receipt": None})
            continue

        best = max(day_entries, key=lambda e: (priority.get(str(e.get("action")), 0), str(e.get("timestamp", ""))))
        action = str(best.get("action") or "unknown")
        if action in {"claimed", "already_checked_in"}:
            verified_days += 1
        elif action == "error":
            error_days += 1
        daily.append(
            {
                "date": day_str,
                "status": action,
                "attempts": len(day_entries),
                "credit": best.get("credit") if action == "claimed" else best.get("today_credit"),
                "streak_days": best.get("streak_days"),
                "timestamp": best.get("timestamp"),
                "error": best.get("error") if action == "error" else None,
            }
        )

    payload = {
        "ok": True,
        "action": "history",
        "days": days,
        "ledger_path": str(state_dir / "history.jsonl"),
        "summary": {
            "verified_checked_in_days": verified_days,
            "missing_days": missing_days,
            "error_days": error_days,
        },
        "daily": daily,
    }
    _emit(payload, pretty=args.pretty)
    return 0


def cmd_schedule(args: argparse.Namespace) -> int:
    sub = args.schedule_action
    state_dir = _resolve_state_dir(args.state_dir)
    plist_path = Path(args.plist_path).expanduser() if args.plist_path else LAUNCH_AGENT_PLIST

    if sub == "status":
        installed = plist_path.is_file()
        config: dict[str, Any] | None = None
        if installed:
            try:
                with plist_path.open("rb") as fh:
                    config = plistlib.load(fh)
            except Exception:
                config = None
        _emit(
            {
                "ok": True,
                "action": "schedule_status",
                "label": LAUNCH_AGENT_LABEL,
                "plist_path": str(plist_path),
                "installed": installed,
                "loaded": _launchd_loaded_status(),
                "calendar_interval": (config or {}).get("StartCalendarInterval"),
                "program_arguments": (config or {}).get("ProgramArguments"),
            },
            pretty=args.pretty,
        )
        return 0

    if sub in {"preview", "install"}:
        if not (0 <= args.hour <= 23 and 0 <= args.minute <= 59):
            _emit({"ok": False, "action": "error", "error": "hour 需在 0-23，minute 需在 0-59"}, pretty=args.pretty)
            return 1
        script_path = Path(__file__).resolve()
        python_path = args.python_bin or sys.executable
        plist_obj = _build_launch_agent_plist(
            script_path=script_path,
            python_path=python_path,
            hour=args.hour,
            minute=args.minute,
            state_dir=state_dir,
            auto_launch=args.auto_launch,
        )
        plist_xml = plistlib.dumps(plist_obj).decode("utf-8")
        if sub == "preview":
            _emit(
                {
                    "ok": True,
                    "action": "schedule_preview",
                    "label": LAUNCH_AGENT_LABEL,
                    "plist_path": str(plist_path),
                    "note": "仅只读预览，未写入系统；获用户确认后执行 `schedule install` 生效",
                    "plist_xml": plist_xml,
                },
                pretty=args.pretty,
            )
            return 0

        if platform.system() != "Darwin":
            _emit({"ok": False, "action": "error", "error": "LaunchAgent 仅支持 macOS"}, pretty=args.pretty)
            return 1

        state_dir.mkdir(parents=True, exist_ok=True)
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        with plist_path.open("wb") as fh:
            plistlib.dump(plist_obj, fh)

        uid = os.getuid()
        subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(plist_path)], capture_output=True, text=True)
        boot = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist_path)], capture_output=True, text=True)
        if boot.returncode != 0:
            _emit(
                {
                    "ok": False,
                    "action": "error",
                    "error": "写入 plist 成功，但 launchctl bootstrap 加载失败",
                    "detail": boot.stderr.strip() or boot.stdout.strip(),
                    "plist_path": str(plist_path),
                },
                pretty=args.pretty,
            )
            return 1

        _emit(
            {
                "ok": True,
                "action": "schedule_installed",
                "label": LAUNCH_AGENT_LABEL,
                "plist_path": str(plist_path),
                "time": f"{args.hour:02d}:{args.minute:02d}",
                "auto_launch": args.auto_launch,
                "loaded": _launchd_loaded_status(),
            },
            pretty=args.pretty,
        )
        return 0

    if sub == "uninstall":
        if platform.system() == "Darwin":
            uid = os.getuid()
            subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(plist_path)], capture_output=True, text=True)
        removed = False
        if plist_path.is_file():
            plist_path.unlink()
            removed = True
        _emit(
            {
                "ok": True,
                "action": "schedule_uninstalled",
                "label": LAUNCH_AGENT_LABEL,
                "plist_path": str(plist_path),
                "removed": removed,
                "loaded": _launchd_loaded_status(),
            },
            pretty=args.pretty,
        )
        return 0

    _emit({"ok": False, "action": "error", "error": f"未知 schedule 子命令: {sub}"}, pretty=args.pretty)
    return 1


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--endpoint-json", help="自定义 endpoint.json 路径（默认 ~/.workbuddy/wbipc/endpoint.json）")
    common.add_argument("--state-dir", help="本地签到台账目录（默认 ~/.local/state/wb-daily-checkin）")
    common.add_argument("--status-path", help=f"覆盖签到状态接口路径（默认 {DEFAULT_STATUS_PATH}）")
    common.add_argument("--claim-path", help=f"覆盖签到领取接口路径（默认 {DEFAULT_CLAIM_PATH}）")
    common.add_argument("--timeout", type=float, default=30.0, help="socket 超时秒数（默认 30）")
    common.add_argument("--no-log", action="store_true", help="本次执行不写入本地台账")
    common.add_argument("--pretty", action="store_true", help="以缩进 JSON 格式输出")

    parser = argparse.ArgumentParser(
        prog="wb_checkin.py",
        description="WorkBuddy 每日自动签到 CLI（幂等签到、环境体检、7 天台账核验、macOS 定时补签）",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", parents=[common], help="查状态 + 未签则幂等领取（默认动作）")
    p_run.add_argument("--auto-launch", action="store_true", help="若 App 未运行则在后台无焦点拉起等待就绪后再签到")
    p_run.add_argument("--wait-seconds", type=int, default=20, help="配合 --auto-launch 最多等待秒数（默认 20）")

    sub.add_parser("status", parents=[common], help="纯只读查询今日签到状态与连签天数")

    p_doc = sub.add_parser("doctor", parents=[common], help="全链路环境与接口连通性体检")
    p_doc.add_argument("--probe-log", action="store_true", help="只读扫描 WorkBuddy 本地日志提取签到接口候选路径")
    p_doc.add_argument("--log-path", help="自定义 main.log 路径")

    p_hist = sub.add_parser("history", parents=[common], help="查看最近 N 天真实签到台账")
    p_hist.add_argument("--days", type=int, default=7, help="统计天数（默认 7，最大 90）")

    p_sched = sub.add_parser("schedule", parents=[common], help="管理 macOS LaunchAgent 定时自动签到")
    p_sched.add_argument("schedule_action", choices=["status", "preview", "install", "uninstall"])
    p_sched.add_argument("--hour", type=int, default=9, help="每日触发小时 0-23（默认 9）")
    p_sched.add_argument("--minute", type=int, default=5, help="每日触发分钟 0-59（默认 5）")
    p_sched.add_argument("--auto-launch", action="store_true", help="定时任务中是否附加 --auto-launch")
    p_sched.add_argument("--python-bin", help="指定定时任务使用的 Python 路径（默认当前 sys.executable）")
    p_sched.add_argument("--plist-path", help="自定义 plist 路径（测试用）")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cmd = args.command or "run"
    if cmd == "run":
        return cmd_run_or_status(args, mode="run")
    if cmd == "status":
        return cmd_run_or_status(args, mode="status")
    if cmd == "doctor":
        return cmd_doctor(args)
    if cmd == "history":
        return cmd_history(args)
    if cmd == "schedule":
        return cmd_schedule(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
