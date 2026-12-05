import json
import sys

import connect_claude_desktop as cd
from fake_mt5 import FakeMT5
from mt5_ai.doctor import run_checks


def test_doctor_on_demo_account_is_ok_and_read_only():
    mt5 = FakeMT5()
    res = run_checks(mt5, now=mt5.now)
    assert res[0][0] == "OK" and any("DEMO" in m for _, m in res) and not any(s == "FAIL" for s, _ in res)
    assert not mt5.sent


def test_doctor_fails_clearly_when_terminal_missing():
    class Down:
        def initialize(self, *a, **k): return False
        def last_error(self): return (-10003, "IPC initialize failed")
    res = run_checks(Down())
    assert res[0][0] == "FAIL" and "Open MetaTrader 5" in res[0][1]


def test_connect_creates_config_without_kronos_and_keeps_other_servers(tmp_path, monkeypatch):
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["x", "--create", "--no-kronos", "--python", "py.exe", "--home", "H"])
    cd.main()
    e = json.loads(cfg.read_text())["mcpServers"]["mt5"]
    assert e["command"] == "py.exe" and "MT5_AI_KRONOS_DIR" not in e["env"] and "MT5_AI_ALLOW_LIVE" not in e["env"]
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}))
    cd.main()
    d = json.loads(cfg.read_text())["mcpServers"]
    assert set(d) == {"other", "mt5"}


def test_existing_mt5_entry_keeps_users_own_env(tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"mcpServers": {"mt5": {"command": "old", "args": [], "env": {"MT5_AI_MAX_DAILY_LOSS_PCT": "9.0", "MT5_AI_MAX_RISK_PCT": "0.5"}}}}))
    cd.merge(str(cfg), cd.server_entry("new.exe", "H", None, "XAUUSD*"))
    e = json.loads(cfg.read_text())["mcpServers"]["mt5"]
    assert e["command"] == "new.exe" and e["env"]["MT5_AI_MAX_DAILY_LOSS_PCT"] == "9.0" and e["env"]["MT5_AI_MAX_RISK_PCT"] == "0.5"


def test_finds_config_in_a_differently_named_claude_folder(tmp_path):
    f = tmp_path / "Claude-Data" / "x" / "claude_desktop_config.json"
    f.parent.mkdir(parents=True)
    f.write_text("{}")
    assert str(f) in cd.candidate_paths({"APPDATA": str(tmp_path)})
