"""Claude Code 升版後的完整磁碟取用權限(claude_fda,spec §7.7;使用者 2026-11-28):
看門狗看新路徑打開了沒、沒有就讓它進清單、打開設定頁、每天寄一封;打開了寄 ✅。真的 launchd 與 TCC 不碰。"""
import dataclasses
import os
import sqlite3

import pytest

from wiki_feeder import claude_fda, repair

NEW = "/opt/homebrew/Caskroom/claude-code/9.9.9/claude"


@pytest.fixture
def fcfg(cfg):
    return dataclasses.replace(cfg, claude_fda=True)


class Mac:
    """假的 TCC 清單與動作紀錄。"""
    def __init__(self, value=None, warm_lists=True):
        self.value, self.warm_lists = value, warm_lists
        self.mail, self.warms, self.panes = [], [], []

    def warm(self, cfg, path):
        self.warms.append(path)
        if self.warm_lists and self.value is None:
            self.value = 0          # macOS 把它加進清單、開關關著
        return "ok"

    def deps(self, path=NEW):
        return repair.Deps(mail=lambda c, s, b: self.mail.append((s, b)), claude_path=lambda c: path,
                           fda_value=lambda p: self.value, fda_warm=self.warm,
                           open_pane=lambda: self.panes.append(1))


def test_tcc_value_is_read_per_path(tmp_path):
    db = tmp_path / "TCC.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE access (service TEXT, client TEXT, auth_value INTEGER)")
    con.executemany("INSERT INTO access VALUES (?, ?, ?)", [
        (claude_fda.SERVICE, "/old/claude", 2), (claude_fda.SERVICE, NEW, 0),
        ("kTCCServiceAccessibility", "/x/claude", 2)])
    con.commit()
    con.close()
    assert claude_fda.fda_value("/old/claude", db) == 2
    assert claude_fda.fda_value(NEW, db) == 0
    assert claude_fda.fda_value("/x/claude", db) is None        # 別的權限不算
    assert claude_fda.fda_value("/nope", db) is None


def test_claude_path_resolves_the_link(fcfg, tmp_path):
    real = tmp_path / "Caskroom" / "1.2.3" / "claude"
    real.parent.mkdir(parents=True)
    real.write_text("#!/bin/sh\n")
    real.chmod(0o755)
    link = tmp_path / "bin" / "claude"
    link.parent.mkdir()
    try:
        link.symlink_to(real)
    except OSError as e:   # Windows 建符號連結要開發人員模式或系統管理員(WinError 1314)
        pytest.skip(f"這台建不了符號連結:{e}")
    assert claude_fda.claude_path(dataclasses.replace(fcfg, claude_cmd=(str(link),))) == os.path.realpath(real)
    assert claude_fda.claude_path(dataclasses.replace(fcfg, claude_cmd=(str(tmp_path / "none"),))) == ""


def test_new_version_is_listed_shown_and_mailed_once_a_day(fcfg):
    mac = Mac()
    assert repair._check_claude_fda(fcfg, mac.deps(), 1e6) == "waiting"
    assert mac.warms == [NEW] and len(mac.panes) == 1
    assert len(mac.mail) == 1 and mac.mail[0][0].startswith("🛑") and "完整磁碟取用權限" in mac.mail[0][0]
    assert NEW in mac.mail[0][1] and "把這一筆的開關打開" in mac.mail[0][1] and "VNC" in mac.mail[0][1]
    for t in (1e6 + 180, 1e6 + 7200):          # 同一天:不再叫 claude、不再開設定頁、不再寄
        repair._check_claude_fda(fcfg, mac.deps(), t)
    assert mac.warms == [NEW] and len(mac.panes) == 1 and len(mac.mail) == 1
    repair._check_claude_fda(fcfg, mac.deps(), 1e6 + 86400)
    assert len(mac.mail) == 2                  # 還沒打開:隔天再提醒


def test_granted_mails_ok_once(fcfg):
    mac = Mac()
    repair._check_claude_fda(fcfg, mac.deps(), 1e6)
    mac.value = claude_fda.GRANTED
    assert repair._check_claude_fda(fcfg, mac.deps(), 1e6 + 180) == "granted"
    assert len(mac.mail) == 2 and mac.mail[1][0].startswith("✅")
    repair._check_claude_fda(fcfg, mac.deps(), 1e6 + 86400)
    assert len(mac.mail) == 2


def test_already_granted_is_silent(fcfg):
    """現在這一版早就打開了(第一次裝上這個功能時):什麼都不做、不寄 ✅。"""
    mac = Mac(value=claude_fda.GRANTED)
    assert repair._check_claude_fda(fcfg, mac.deps(), 1e6) == "granted"
    assert mac.mail == [] and mac.warms == [] and mac.panes == []


def test_not_listed_retries_with_gap_then_says_add_by_hand(fcfg):
    mac = Mac(warm_lists=False)
    t = 1e6
    repair._check_claude_fda(fcfg, mac.deps(), t)
    repair._check_claude_fda(fcfg, mac.deps(), t + 180)
    assert len(mac.warms) == 1                         # 沒進清單:下一輪(3 分鐘後)不馬上再叫
    for i in range(1, claude_fda.MAX_WARMS + 2):
        repair._check_claude_fda(fcfg, mac.deps(), t + i * claude_fda.WARM_GAP)
    assert len(mac.warms) == claude_fda.MAX_WARMS      # 有上限:每次都叫一次真的 claude
    assert "Command+Shift+G" in mac.mail[-1][1]


def test_off_for_friends(fcfg):
    mac = Mac()
    repair._check_claude_fda(dataclasses.replace(fcfg, claude_fda=False), mac.deps(), 1e6)
    repair._check_claude_fda(fcfg, mac.deps(path=""), 1e6)    # 找不到 claude
    assert mac.mail == [] and mac.warms == []


def test_ok_mail_retried_when_smtp_fails(fcfg):
    mac = Mac()
    repair._check_claude_fda(fcfg, mac.deps(), 1e6)
    mac.value = claude_fda.GRANTED
    d = mac.deps()

    def down(c, s, b):
        raise OSError("smtp down")
    d.mail = down
    repair._check_claude_fda(fcfg, d, 1e6 + 180)
    repair._check_claude_fda(fcfg, mac.deps(), 1e6 + 360)
    assert len(mac.mail) == 2 and mac.mail[1][0].startswith("✅")


def test_the_job_starts_claude_itself_and_touches_no_cloud_drive(tmp_path):
    """權限算在 launchd 直接啟動的那個程式頭上:第一個參數不是 claude,新版就永遠進不了清單。
    hook 只碰受完整磁碟取用權限保護的本機資料夾:碰雲端硬碟會另外跳視窗。"""
    args = claude_fda.job_args(NEW, tmp_path / "touch.sh")
    assert args[0] == NEW and "--settings" in args
    assert args[args.index("--setting-sources") + 1] == "project"     # 不載入使用者自己的 hook
    script = claude_fda.hook_script(tmp_path / "result.txt")
    assert all(rel in script for rel in claude_fda.TOUCH)
    assert "CloudStorage" not in script and "Mobile Documents" not in script
    assert script.rstrip().endswith('} > "$OUT" 2>&1') and claude_fda.DONE in script
