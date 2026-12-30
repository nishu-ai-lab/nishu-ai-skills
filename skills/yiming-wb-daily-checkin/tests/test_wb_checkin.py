#!/usr/bin/env python3
"""End-to-end tests for yiming-wb-daily-checkin using a local mock wbipc unix socket."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import plistlib
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parent.parent
CLI = SKILL_DIR / "scripts" / "wb_checkin.py"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class MockWbIpcServer:
    """In-process mock of WorkBuddy's wbipc unix socket protocol."""

    def __init__(self, sock_path: Path, ticket: str, handlers: dict[str, tuple[int, dict[str, Any]]]):
        self.sock_path = sock_path
        self.ticket = ticket
        self.handlers = handlers
        self.calls: list[str] = []
        self.reject_auth = False
        self._stop = threading.Event()
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(str(sock_path))
        self._srv.listen(5)
        self._srv.settimeout(0.2)
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        try:
            self._srv.close()
        except Exception:
            pass
        if self.sock_path.exists():
            self.sock_path.unlink()

    def _proof(self, role: str, cnonce: str, snonce: str) -> str:
        prefix = "wbipc-s" if role == "server" else "wbipc-c"
        transcript = b""
        for part in (prefix, "1", str(self.sock_path), cnonce, snonce):
            encoded = part.encode("utf-8")
            transcript += len(encoded).to_bytes(4, "big") + encoded
        return _b64url(hmac.new(self.ticket.encode("utf-8"), transcript, hashlib.sha256).digest())

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                self._handle_conn(conn)

    def _handle_conn(self, conn: socket.socket) -> None:
        buf = b""

        def recv_json() -> dict[str, Any] | None:
            nonlocal buf
            while b"\n" not in buf:
                chunk = conn.recv(65536)
                if not chunk:
                    return None
                buf += chunk
            line, buf = buf.split(b"\n", 1)
            return json.loads(line.decode("utf-8"))

        def send_json(obj: dict[str, Any]) -> None:
            conn.sendall((json.dumps(obj) + "\n").encode("utf-8"))

        hello = recv_json()
        if not hello or hello.get("type") != "session_hello":
            return
        snonce = "mock-server-nonce-123"
        send_json({"type": "session_challenge", "server_nonce": snonce})

        prove = recv_json()
        if not prove or prove.get("type") != "session_prove":
            return
        expected = self._proof("client", str(hello["client_nonce"]), snonce)
        if self.reject_auth or prove.get("client_proof") != expected:
            send_json({"type": "session_error", "reason": "bad_proof", "ticket": self.ticket})
            return
        send_json({"type": "session_hello_ack"})

        while True:
            req = recv_json()
            if req is None:
                return
            method = req.get("method")
            rid = req.get("id")
            if method == "broker/GetPipe":
                send_json({"jsonrpc": "2.0", "id": rid, "result": {"channel": "ch1"}})
            elif method == "ch1/http.fetch":
                path = req["params"]["path"]
                self.calls.append(path)
                status, body = self.handlers.get(path, (404, {"error": "not found"}))
                body_b64 = base64.b64encode(json.dumps(body).encode("utf-8")).decode("ascii")
                send_json({"jsonrpc": "2.0", "id": rid, "result": {"status": status, "body_b64": body_b64}})
            else:
                send_json({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unknown"}})


class TestWbDailyCheckin(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="wb_checkin_test_")
        self.root = Path(self._tmp.name)
        self.sock_path = self.root / "wbipc.sock"
        self.endpoint_json = self.root / "endpoint.json"
        self.state_dir = self.root / "state"
        self.ticket = "super-secret-ticket-99887766"
        self.endpoint_json.write_text(
            json.dumps({"endpoint": str(self.sock_path), "ticket": self.ticket}),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        cmd = [
            sys.executable,
            "-B",
            str(CLI),
            *args,
            "--endpoint-json",
            str(self.endpoint_json),
            "--state-dir",
            str(self.state_dir),
        ]
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_claim_and_idempotent_second_run_and_history(self) -> None:
        handlers = {
            "/v2/billing/meter/checkin-activity-status": (
                200,
                {"code": 0, "data": {"active": True, "today_checked_in": False, "today_credit": 100, "streak_days": 4}},
            ),
            "/v2/billing/meter/daily-checkin": (
                200,
                {"code": 0, "data": {"credit": 100, "streak_days": 5, "is_streak_day": True}},
            ),
        }
        srv = MockWbIpcServer(self.sock_path, self.ticket, handlers)
        srv.start()
        try:
            # 1) status is read-only: must not call daily-checkin
            p_status = self._run_cli("status")
            self.assertEqual(p_status.returncode, 0, p_status.stderr)
            res_status = json.loads(p_status.stdout)
            self.assertEqual(res_status["action"], "status")
            self.assertFalse(res_status["today_checked_in"])
            self.assertNotIn("/v2/billing/meter/daily-checkin", srv.calls)

            # 2) default run claims credits and records ledger
            p_claim = self._run_cli()
            self.assertEqual(p_claim.returncode, 0, p_claim.stderr)
            res_claim = json.loads(p_claim.stdout)
            self.assertEqual(res_claim["action"], "claimed")
            self.assertEqual(res_claim["credit"], 100)
            self.assertEqual(res_claim["streak_days"], 5)

            # 3) second run after status flips is idempotent
            handlers["/v2/billing/meter/checkin-activity-status"] = (
                200,
                {"code": 0, "data": {"active": True, "today_checked_in": True, "today_credit": 100, "streak_days": 5}},
            )
            srv.calls.clear()
            p_again = self._run_cli("run")
            self.assertEqual(p_again.returncode, 0)
            res_again = json.loads(p_again.stdout)
            self.assertEqual(res_again["action"], "already_checked_in")
            self.assertNotIn("/v2/billing/meter/daily-checkin", srv.calls)

            # 4) history verifies today as claimed and earlier days as missing (never faked)
            p_hist = self._run_cli("history", "--days", "3")
            self.assertEqual(p_hist.returncode, 0)
            hist = json.loads(p_hist.stdout)
            self.assertEqual(hist["summary"]["verified_checked_in_days"], 1)
            self.assertEqual(hist["summary"]["missing_days"], 2)
            self.assertEqual(hist["daily"][-1]["status"], "claimed")
        finally:
            srv.stop()

    def test_inactive_and_rejected_return_code_2(self) -> None:
        handlers = {
            "/v2/billing/meter/checkin-activity-status": (200, {"code": 0, "data": {"active": False}}),
        }
        srv = MockWbIpcServer(self.sock_path, self.ticket, handlers)
        srv.start()
        try:
            p_skip = self._run_cli("run")
            self.assertEqual(p_skip.returncode, 2)
            self.assertEqual(json.loads(p_skip.stdout)["action"], "skip")

            handlers["/v2/billing/meter/checkin-activity-status"] = (
                200,
                {"code": 0, "data": {"active": True, "today_checked_in": False, "today_credit": 100, "streak_days": 1}},
            )
            handlers["/v2/billing/meter/daily-checkin"] = (200, {"code": 4001, "msg": "活动已结束"})
            p_rej = self._run_cli("run")
            self.assertEqual(p_rej.returncode, 2)
            rej = json.loads(p_rej.stdout)
            self.assertEqual(rej["action"], "claim_rejected")
            self.assertEqual(rej["msg"], "活动已结束")
        finally:
            srv.stop()

    def test_ticket_redacted_on_auth_failure_and_404_log_probe(self) -> None:
        handlers: dict[str, tuple[int, dict[str, Any]]] = {}
        srv = MockWbIpcServer(self.sock_path, self.ticket, handlers)
        srv.reject_auth = True
        srv.start()
        try:
            p_auth = self._run_cli("run")
            self.assertEqual(p_auth.returncode, 1)
            self.assertNotIn(self.ticket, p_auth.stdout)
            self.assertNotIn(self.ticket, p_auth.stderr)
            ledger_text = (self.state_dir / "history.jsonl").read_text(encoding="utf-8")
            self.assertNotIn(self.ticket, ledger_text)

            # Turn auth back on to verify 404 hint + doctor --probe-log
            srv.reject_auth = False
            p_404 = self._run_cli("status")
            self.assertEqual(p_404.returncode, 1)
            self.assertIn("404", json.loads(p_404.stdout)["error"])

            fake_log = self.root / "main.log"
            fake_log.write_text(
                "INFO POST /v3/billing/meter/daily-checkin-new 200\n"
                "INFO POST /v3/billing/meter/checkin-activity-status 200\n",
                encoding="utf-8",
            )
            p_doc = self._run_cli("doctor", "--probe-log", "--log-path", str(fake_log))
            self.assertEqual(p_doc.returncode, 2)
            doc = json.loads(p_doc.stdout)
            self.assertTrue(doc["checks"]["ipc_handshake_ok"])
            self.assertIn("/v3/billing/meter/daily-checkin-new", doc["log_probe"]["candidate_paths"])
        finally:
            srv.stop()

    def test_missing_endpoint_and_schedule_preview(self) -> None:
        self.endpoint_json.unlink()
        p_missing = self._run_cli("status")
        self.assertEqual(p_missing.returncode, 1)
        self.assertFalse(json.loads(p_missing.stdout)["ok"])

        p_prev = self._run_cli("schedule", "preview", "--hour", "8", "--minute", "30", "--auto-launch")
        self.assertEqual(p_prev.returncode, 0, p_prev.stderr)
        prev = json.loads(p_prev.stdout)
        self.assertEqual(prev["action"], "schedule_preview")
        parsed_plist = plistlib.loads(prev["plist_xml"].encode("utf-8"))
        self.assertEqual(parsed_plist["StartCalendarInterval"], {"Hour": 8, "Minute": 30})
        self.assertIn("--auto-launch", parsed_plist["ProgramArguments"])


if __name__ == "__main__":
    unittest.main()
