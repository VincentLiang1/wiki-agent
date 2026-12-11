"""Claude Code 升版後的完整磁碟取用權限(claude_fda,spec §7.7;使用者 2026-11-28、12-04):
看門狗看新路徑打開了沒;沒打開、而且背景工作階段真的碰壁了(tccd 的 log),才讓它進清單、打開設定頁、
每天寄一封;寄過的打開了寄 ✅。真的 launchd、TCC 與 log 不碰。"""
import dataclasses
import os
import sqlite3

import pytest

from wiki_feeder import claude_fda, repair

NEW = "/opt/homebrew/Caskroom/claude-code/9.9.9/claude"


@pytest.fixture
def fcfg(cfg):
    return dataclasses.replace(cfg, claude_fda=True)


T0 = 1e6


class Mac:
    """假的 TCC 清單、tccd 的碰壁紀錄與動作紀錄。"""
    def __init__(self, value=None, warm_lists=True, hit_at=None):
        self.value, self.warm_lists = value, warm_lists
        self.mail, self.warms, self.panes, self.scans = [], [], [], []
        self.hit_times = [] if hit_at is None else [hit_at]

    def hits(self, path, since, until):
        self.scans.append((since, until))
        return [(f"t={t}", "kTCCServiceFileProviderDomain") for t in self.hit_times if since <= t < until]

    def warm(self, cfg, path):
        self.warms.append(path)
        if self.warm_lists and self.value is None:
            self.value = 0          # macOS 把它加進清單、開關關著
        return "ok"

    def deps(self, path=NEW):
        return repair.Deps(mail=lambda c, s, b: self.mail.append((s, b)), claude_path=lambda c: path,
                           fda_value=lambda p: self.value, fda_warm=self.warm, fda_hits=self.hits,
                           open_pane=lambda: self.panes.append(1), now=lambda: self.clock)

    clock = T0


def hit_round(fcfg, mac, at=T0):
    """第一輪定下掃描起點,碰壁發生在之後,下一輪才看得到(跟真的一樣:不回頭算裝上之前的)。"""
    repair._check_claude_fda(fcfg, mac.deps(), at)
    mac.hit_times.append(at + 60)
    return repair._check_claude_fda(fcfg, mac.deps(), at + 180)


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


def test_upgrade_without_a_hit_is_silent(fcfg):
    """使用者 2026-12-04:沒去開也都能用——升版本身不寄信、不叫 claude、不開設定頁,只看 log。"""
    mac = Mac()
    for t in (T0, T0 + 180, T0 + 86400, T0 + 2 * 86400):
        assert repair._check_claude_fda(fcfg, mac.deps(), t) == "quiet"
    assert mac.mail == [] and mac.warms == [] and mac.panes == []
    assert len(mac.scans) == 3                       # 第一輪只定起點,之後每輪都看


def test_hits_before_the_first_round_are_ignored(fcfg):
    """裝上之前的(含 11-28 做法自己讓新版進清單的那一次)不回頭算,否則一 deploy 就寄一封假警報。"""
    mac = Mac(hit_at=T0 - 600)
    repair._check_claude_fda(fcfg, mac.deps(), T0)
    repair._check_claude_fda(fcfg, mac.deps(), T0 + 180)
    assert mac.mail == [] and mac.scans and mac.scans[0][0] >= T0 - claude_fda.SCAN_MARGIN - 1


def test_hit_lists_shows_and_mails_once_a_day(fcfg):
    mac = Mac()
    assert hit_round(fcfg, mac) == "waiting"
    assert mac.warms == [NEW] and len(mac.panes) == 1
    assert len(mac.mail) == 1 and mac.mail[0][0].startswith("🛑") and "完整磁碟取用權限" in mac.mail[0][0]
    body = mac.mail[0][1]
    assert NEW in body and "把這一筆的開關打開" in body and "VNC" in body
    assert "OneDrive／雲端硬碟管理的檔案" in body and f"t={T0 + 60}" in body    # 寫明被擋在哪裡
    for t in (T0 + 360, T0 + 7200):               # 同一天:不再叫 claude、不再開設定頁、不再寄
        repair._check_claude_fda(fcfg, mac.deps(), t)
    assert mac.warms == [NEW] and len(mac.panes) == 1 and len(mac.mail) == 1
    repair._check_claude_fda(fcfg, mac.deps(), T0 + 86400)
    assert len(mac.mail) == 2                      # 碰壁過、還沒打開:隔天再提醒


def test_warm_itself_is_not_counted_as_a_hit(fcfg):
    """warm 讓新版碰受保護的資料夾,tccd 也記成碰壁:掃描位置要跳過它跑的那段,不然下次升版又自己觸發。"""
    mac = Mac()
    real_warm = mac.warm

    def warm(cfg, path):
        mac.clock = T0 + 300
        mac.hit_times.append(T0 + 250)            # warm 自己留下的紀錄
        return real_warm(cfg, path)
    mac.warm = warm
    hit_round(fcfg, mac)
    since = [s for s, _ in mac.scans]
    repair._check_claude_fda(fcfg, mac.deps(), T0 + 360)
    assert mac.scans[-1][0] > T0 + 250 and mac.scans[-1][0] not in since


def test_log_failure_keeps_the_cursor(fcfg):
    """讀不到 log 時掃描位置不動:下一輪把那段重看,碰壁不會漏掉。"""
    mac = Mac()
    repair._check_claude_fda(fcfg, mac.deps(), T0)
    d = mac.deps()

    def broken(path, since, until):
        raise RuntimeError("log show 失敗")
    d.fda_hits = broken
    with pytest.raises(RuntimeError):
        repair._check_claude_fda(fcfg, d, T0 + 180)
    mac.hit_times.append(T0 + 60)
    repair._check_claude_fda(fcfg, mac.deps(), T0 + 360)
    assert len(mac.mail) == 1


def test_granted_mails_ok_once(fcfg):
    mac = Mac()
    hit_round(fcfg, mac)
    mac.value = claude_fda.GRANTED
    assert repair._check_claude_fda(fcfg, mac.deps(), T0 + 360) == "granted"
    assert len(mac.mail) == 2 and mac.mail[1][0].startswith("✅")
    repair._check_claude_fda(fcfg, mac.deps(), T0 + 86400)
    assert len(mac.mail) == 2


def test_granted_without_a_reminder_sends_no_ok(fcfg):
    """沒碰壁、沒寄過 🛑 的,使用者自己去打開了:不寄 ✅(他沒在等這封)。"""
    mac = Mac()
    repair._check_claude_fda(fcfg, mac.deps(), T0)
    repair._check_claude_fda(fcfg, mac.deps(), T0 + 180)
    mac.value = claude_fda.GRANTED
    assert repair._check_claude_fda(fcfg, mac.deps(), T0 + 360) == "granted"
    assert mac.mail == []


def test_already_granted_is_silent(fcfg):
    """現在這一版早就打開了:什麼都不做、不寄 ✅、不讀 log。"""
    mac = Mac(value=claude_fda.GRANTED)
    assert repair._check_claude_fda(fcfg, mac.deps(), T0) == "granted"
    assert mac.mail == [] and mac.warms == [] and mac.panes == [] and mac.scans == []


def test_not_listed_retries_with_gap_then_says_add_by_hand(fcfg):
    mac = Mac(warm_lists=False)
    hit_round(fcfg, mac)
    repair._check_claude_fda(fcfg, mac.deps(), T0 + 360)
    assert len(mac.warms) == 1                         # 沒進清單:下一輪(3 分鐘後)不馬上再叫
    for i in range(1, claude_fda.MAX_WARMS + 2):
        mac.clock = T0 + 180 + i * claude_fda.WARM_GAP
        repair._check_claude_fda(fcfg, mac.deps(), mac.clock)
    assert len(mac.warms) == claude_fda.MAX_WARMS      # 有上限:每次都叫一次真的 claude
    assert "Command+Shift+G" in mac.mail[-1][1]


def test_off_for_friends(fcfg):
    mac = Mac()
    repair._check_claude_fda(dataclasses.replace(fcfg, claude_fda=False), mac.deps(), 1e6)
    mac.hit_times.append(T0 + 60)
    repair._check_claude_fda(dataclasses.replace(fcfg, claude_fda=False), mac.deps(), T0 + 180)
    repair._check_claude_fda(fcfg, mac.deps(path=""), 1e6)    # 找不到 claude
    assert mac.mail == [] and mac.warms == [] and mac.scans == []


def test_ok_mail_retried_when_smtp_fails(fcfg):
    mac = Mac()
    hit_round(fcfg, mac)
    mac.value = claude_fda.GRANTED
    d = mac.deps()

    def down(c, s, b):
        raise OSError("smtp down")
    d.mail = down
    repair._check_claude_fda(fcfg, d, T0 + 360)
    repair._check_claude_fda(fcfg, mac.deps(), T0 + 540)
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


# tccd 的 log 實際長相(2026-12-04 從這台抄下、刪掉不相干的欄位;路徑去掉 Homebrew 的 @ 後綴,公開 repo 的禁字掃描會擋)
TCC_LOG = f"""Timestamp               Ty Process[PID:TID]
2026-12-04 09:21:41.373 Df tccd[423:3153ba8] [com.apple.TCC:access] AUTHREQ_CTX: msgID=417.80700, function=TCCAccessRequest, service=kTCCServiceSystemPolicyAllFiles, preflight=no, query=1
2026-12-04 09:21:41.373 Df tccd[423:3153ba8] [com.apple.TCC:access] AUTHREQ_ATTRIBUTION: msgID=417.80700, attribution={{responsible={{TCCDProcess: identifier=com.anthropic.claude-code, pid=85456, auid=501, euid=501, responsible_path={NEW}, binary_path={NEW}}}, accessing={{TCCDProcess: identifier=com.apple.ls, pid=85470, binary_path=/bin/ls}}}}
2026-12-04 09:21:41.396 Df tccd[423:3153ba8] [com.apple.TCC:access] AUTHREQ_RESULT: msgID=417.80700, authValue=0, authReason=5, authVersion=1, desired_auth=0, error=(null),
2026-12-04 09:30:00.100 Df tccd[671:1] [com.apple.TCC:access] AUTHREQ_CTX: msgID=661.5, function=TCCAccessRequest, service=kTCCServiceFileProviderDomain, preflight=no
2026-12-04 09:30:00.100 Df tccd[671:1] [com.apple.TCC:access] AUTHREQ_ATTRIBUTION: msgID=661.5, attribution={{responsible={{TCCDProcess: identifier=com.anthropic.claude-code, pid=1, responsible_path={NEW}, binary_path={NEW}}}, accessing={{TCCDProcess: identifier=x, pid=2, binary_path=/bin/cat}}}}
2026-12-04 09:31:00.100 Df tccd[671:1] [com.apple.TCC:access] AUTHREQ_CTX: msgID=661.6, function=TCCAccessRequest, service=kTCCServiceFileProviderDomain, preflight=no
2026-12-04 09:31:00.100 Df tccd[671:1] [com.apple.TCC:access] AUTHREQ_ATTRIBUTION: msgID=661.6, attribution={{responsible={{TCCDProcess: identifier=com.anthropic.claude-code, pid=1, responsible_path={NEW}, binary_path={NEW}}}, accessing={{TCCDProcess: identifier=x, pid=2, binary_path=/bin/cat}}}}
2026-12-04 09:31:00.200 Df tccd[671:1] [com.apple.TCC:access] AUTHREQ_RESULT: msgID=661.6, authValue=2, authReason=2, authVersion=1
2026-12-04 09:40:00.100 Df tccd[423:1] [com.apple.TCC:access] AUTHREQ_CTX: msgID=9.9, function=TCCAccessRequest, service=kTCCServiceSystemPolicyAllFiles, preflight=no
2026-12-04 09:40:00.100 Df tccd[423:1] [com.apple.TCC:access] AUTHREQ_ATTRIBUTION: msgID=9.9, attribution={{responsible={{TCCDProcess: identifier=python3, pid=3, responsible_path=/py/bin/python3.12, binary_path=/py/bin/python3.12}}, accessing={{TCCDProcess: identifier=com.anthropic.claude-code, pid=4, responsible_path={NEW}, binary_path={NEW}}}}}
2026-12-04 09:40:00.200 Df tccd[423:1] [com.apple.TCC:access] AUTHREQ_RESULT: msgID=9.9, authValue=0, authReason=5, authVersion=1
"""


def test_parse_hits_counts_only_unallowed_requests_charged_to_claude():
    """被拒的算、跳視窗還沒回答(沒有 RESULT)的算、允許的不算;
    從 python 叫的 claude(負責程式是 python)不算——那是攝入與修理,本來就有權限。"""
    assert claude_fda.parse_hits(TCC_LOG, NEW) == [
        ("2026-12-04 09:21:41", "kTCCServiceSystemPolicyAllFiles"),
        ("2026-12-04 09:30:00", "kTCCServiceFileProviderDomain")]
    assert claude_fda.parse_hits(TCC_LOG, "/opt/homebrew/Caskroom/claude-code/1.0.0/claude") == []


def test_describe_names_the_service_and_caps_the_list():
    found = [(f"2026-12-04 10:0{i}:00", "kTCCServiceSystemPolicyAllFiles") for i in range(7)]
    text = claude_fda.describe(found)
    assert "完整磁碟取用權限保護的資料夾" in text and "另外還有 2 次" in text and text.count("\n- 2026") == 4
