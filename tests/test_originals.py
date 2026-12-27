"""原件同步(originals.py,spec §3.8):手機 App 的 iCloud 原件資料夾 → 本機原件樹。

全部在 tmp_path:假的 iCloud 原件資料夾、假的原件樹,絕不碰真的 iCloud 與 Raw_Sources。
"""
from __future__ import annotations

import datetime
import errno
import hashlib
import json
import os
import subprocess
import unicodedata
from dataclasses import replace
from pathlib import Path

import pytest

from wiki_feeder import collect as collect_mod
from wiki_feeder import mover, originals
from wiki_feeder.config import Config, ConfigError, RepoConfig

GOOD = """
[inbox]
icloud = "/tmp/wb"
[wiki]
dir = "/tmp/wiki"
raw = "/tmp/raw"
"""


@pytest.fixture
def downloads(monkeypatch) -> list[Path]:
    """要求雲端下載(iCloud 的 brctl、Drive 的讀一個位元組)一律記下、不真的跑;哪個來源記在 download_srcs。"""
    got: list[Path] = []
    srcs: list[originals.Source] = []
    monkeypatch.setattr(originals, "_request_download", lambda path, src: (got.append(path), srcs.append(src)))
    downloads_srcs[:] = []
    downloads_srcs.append(srcs)
    return got


downloads_srcs: list[list] = []


@pytest.fixture
def ocfg(cfg: Config, tmp_path: Path, downloads) -> Config:
    src = tmp_path / "icloud-app" / "LLM_Wiki" / "Raw_Sources"
    dest = tmp_path / "Raw_Sources"
    src.mkdir(parents=True)
    dest.mkdir(parents=True)
    return replace(cfg, orig_src=src, orig_dest=dest, raw_roots=(dest,))


def put(root: Path, rel: str, data: bytes = b"content") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def two_rounds(c: Config) -> originals.OrigReport:
    """第一輪只記下大小與修改時間(還在變動的不複製),第二輪才做。"""
    first = originals.sync(c)
    assert not first.copied and not first.moved
    return originals.sync(c)


def receipts(c: Config) -> list[dict]:
    p = c.orig_src / originals.RECEIPT
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def test_copies_verified_to_same_relative_path_and_keeps_source_when_delete_off(ocfg):
    """預設只複製(朋友的 Wiki Agent):同一個相對路徑、內容一樣,iCloud 那份留著、不寫收據。"""
    put(ocfg.orig_src, "會議/2026-12-21_101500_週會.md", b"weekly")
    r = two_rounds(ocfg)
    assert r.copied == ["會議/2026-12-21_101500_週會.md"]
    assert (ocfg.orig_dest / "會議/2026-12-21_101500_週會.md").read_bytes() == b"weekly"
    assert (ocfg.orig_src / "會議/2026-12-21_101500_週會.md").exists()
    assert not (ocfg.orig_src / originals.RECEIPT).exists()
    assert not r.alerts


def test_skips_pending_receipt_hidden_office_lock_tmp_and_system_dirs(ocfg):
    """最上層「_」開頭(_pending/、_moved.jsonl)、任何一層「.」開頭、~$、.tmp、原件樹的系統資料夾名都不同步。"""
    for rel in ("_pending/a.pdf", "_staging/a.pdf", "_moved.jsonl", "_x.pdf", ".DS_Store", "g/.hidden.pdf", ".dir/a.pdf",
                "g/~$doc.docx", "g/a.tmp", "Inbox/a.pdf"):
        put(ocfg.orig_src, rel)
    put(ocfg.orig_src, "g/_underscore_inside_ok.pdf")
    c = replace(ocfg, raw_skip_dirs=ocfg.raw_skip_dirs + ("Inbox",))
    r = two_rounds(c)
    assert r.copied == ["g/_underscore_inside_ok.pdf"]
    assert sorted(p.relative_to(c.orig_dest).as_posix() for p in c.orig_dest.rglob("*") if p.is_file()) == [
        "g/_underscore_inside_ok.pdf"]


def test_waits_a_round_before_copying_and_again_when_source_changes(ocfg):
    """來源要連續兩輪大小與修改時間不變才複製:iCloud 還在寫、App 剛重送的不可複製半份。"""
    p = put(ocfg.orig_src, "g/a.pdf", b"v1")
    assert originals.sync(ocfg).waiting == ["g/a.pdf"]
    p.write_bytes(b"v1-more")
    os.utime(p, ns=(p.stat().st_atime_ns, p.stat().st_mtime_ns + 10**9))
    r = originals.sync(ocfg)
    assert r.waiting == ["g/a.pdf"] and not (ocfg.orig_dest / "g/a.pdf").exists()
    assert originals.sync(ocfg).copied == ["g/a.pdf"]
    assert (ocfg.orig_dest / "g/a.pdf").read_bytes() == b"v1-more"


def test_conflict_never_overwrites_and_saves_new_version_as_suffix_2(ocfg):
    """本機已有內容不同的同名檔(手機重送改過的新版):舊的不動、新版另存 `a_2.pdf`(使用者 2026-12-21 選);
    收據記手機那邊的路徑與新版的 sha256,照常刪 iCloud 那份、不警示。"""
    put(ocfg.orig_dest, "g/a.pdf", b"mac version")
    put(ocfg.orig_src, "g/a.pdf", b"phone version")
    c = replace(ocfg, orig_delete=True)
    r = two_rounds(c)
    assert r.copied == ["g/a.pdf"] and r.renamed == ["g/a.pdf"] and r.moved == ["g/a.pdf"] and not r.alerts
    assert (c.orig_dest / "g/a.pdf").read_bytes() == b"mac version"
    assert (c.orig_dest / "g/a_2.pdf").read_bytes() == b"phone version"
    assert not (c.orig_src / "g/a.pdf").exists()
    rec = receipts(c)
    assert [(x["path"], x["sha256"]) for x in rec] == [("g/a.pdf", hashlib.sha256(b"phone version").hexdigest())]


def test_resend_after_old_version_moved_goes_to_next_free_suffix_and_reuses_same_content(ocfg):
    """重送好幾次:舊版已在電腦,第二版進 _2、第三版進 _3;同一版又出現就認得是 _2 那份,不再多存一份。"""
    c = replace(ocfg, orig_delete=True)
    for v in (b"v1", b"v2", b"v3", b"v2"):
        put(c.orig_src, "會議/2026-12-21_101500_週會.md", v)
        two_rounds(c)
    names = sorted(x.name for x in (c.orig_dest / "會議").iterdir())
    assert names == ["2026-12-21_101500_週會.md", "2026-12-21_101500_週會_2.md", "2026-12-21_101500_週會_3.md"]
    assert (c.orig_dest / "會議/2026-12-21_101500_週會_2.md").read_bytes() == b"v2"
    assert len(receipts(c)) == 3   # 第四次(又是 v2)收據已有同一筆,不重寫


def test_copy_only_mode_remembers_the_suffixed_name(ocfg, monkeypatch):
    """只複製模式:另存到 _2 的那份也記得,之後每輪不重算雜湊。"""
    put(ocfg.orig_dest, "g/a.pdf", b"old")
    put(ocfg.orig_src, "g/a.pdf", b"new")
    two_rounds(ocfg)
    calls: list[Path] = []
    real = originals.sha256_of
    monkeypatch.setattr(originals, "sha256_of", lambda p: calls.append(p) or real(p))
    originals.sync(ocfg)
    assert calls == []


def test_gives_up_with_alert_after_max_suffix(ocfg, monkeypatch):
    """另存到上限(MAX_SUFFIX)都撞名:停下來、不刪雲端那份、寄警示(文字固定,每輪一樣才去重得掉)。"""
    monkeypatch.setattr(originals, "MAX_SUFFIX", 3)
    for name, data in (("a.pdf", b"1"), ("a_2.pdf", b"2"), ("a_3.pdf", b"3")):
        put(ocfg.orig_dest, "g/" + name, data)
    put(ocfg.orig_src, "g/a.pdf", b"phone")
    c = replace(ocfg, orig_delete=True)
    r = two_rounds(c)
    assert r.conflicts == ["g/a.pdf"] and not r.copied and not r.moved
    assert r.alerts == [originals.conflict_alert("g/a.pdf", "iCloud")] and originals.sync(c).alerts == r.alerts
    assert (c.orig_src / "g/a.pdf").exists() and not receipts(c)


def test_placeholder_is_requested_and_deferred_not_failed(ocfg, monkeypatch, downloads):
    """佔位檔(內容還在雲端):請 iCloud 下載,這輪不做、不算失敗、不警示。"""
    p = put(ocfg.orig_src, "g/a.pdf")
    ino = p.stat().st_ino
    monkeypatch.setattr(originals, "is_placeholder", lambda st: st.st_ino == ino)
    r1 = originals.sync(ocfg)
    r = originals.sync(ocfg)
    assert r1.waiting == ["g/a.pdf"] and r.waiting == ["g/a.pdf"]
    assert downloads == [p, p] and not r.alerts and not (ocfg.orig_dest / "g/a.pdf").exists()
    put(ocfg.orig_src, ".b.pdf.icloud")   # 舊式佔位檔:請它下載真名
    originals.sync(ocfg)
    assert ocfg.orig_src / "b.pdf" in downloads


def test_delete_writes_receipt_first_then_deletes(ocfg, monkeypatch):
    """收據先、刪除後:刪的那一刻收據已經在,而且格式是跟 App 的約定。"""
    data = b"original bytes"
    put(ocfg.orig_src, "合約/2026-12-21_090000_合約.pdf", data)
    c = replace(ocfg, orig_delete=True)
    seen_at_unlink: list[list[dict]] = []
    real_unlink = os.unlink

    def spy(path, *a, **kw):
        if Path(path).is_relative_to(c.orig_src):
            seen_at_unlink.append(receipts(c))
        return real_unlink(path, *a, **kw)

    monkeypatch.setattr(originals.os, "unlink", spy)
    r = two_rounds(c)
    assert r.moved == ["合約/2026-12-21_090000_合約.pdf"]
    assert not (c.orig_src / "合約/2026-12-21_090000_合約.pdf").exists()
    assert (c.orig_dest / "合約/2026-12-21_090000_合約.pdf").read_bytes() == data
    assert len(seen_at_unlink) == 1 and len(seen_at_unlink[0]) == 1
    rec = receipts(c)[0]
    assert set(rec) == {"path", "sha256", "size", "moved_at"}
    assert rec["path"] == "合約/2026-12-21_090000_合約.pdf"
    assert rec["sha256"] == hashlib.sha256(data).hexdigest() and len(rec["sha256"]) == 64
    assert rec["size"] == len(data)
    assert datetime.datetime.fromisoformat(rec["moved_at"]).utcoffset() is not None


def test_receipt_write_failure_keeps_icloud_copy(ocfg):
    """收據寫不進去就不刪 iCloud 那份(不然 App 看到「不見了又沒收據」)。"""
    (ocfg.orig_src / originals.RECEIPT).mkdir()   # 寫不進去的收據
    put(ocfg.orig_src, "g/a.pdf")
    c = replace(ocfg, orig_delete=True)
    r = two_rounds(c)
    assert r.copied == ["g/a.pdf"] and not r.moved
    assert (c.orig_src / "g/a.pdf").exists()


def test_receipt_placeholder_defers_delete(ocfg, monkeypatch, downloads):
    """收據檔被 iCloud 釋放成佔位檔:先請它下載,這輪不刪。"""
    rp = put(ocfg.orig_src, originals.RECEIPT, b"")
    ino = rp.stat().st_ino
    monkeypatch.setattr(originals, "is_placeholder", lambda st: st.st_ino == ino)
    put(ocfg.orig_src, "g/a.pdf")
    r = two_rounds(replace(ocfg, orig_delete=True))
    assert not r.moved and (ocfg.orig_src / "g/a.pdf").exists() and rp in downloads


def test_same_content_already_on_mac_still_gets_receipt_and_delete(ocfg):
    """本機已有同內容(之前只複製、後來才打開刪除,或寫完收據前當掉):照樣留收據、刪 iCloud 那份。"""
    put(ocfg.orig_dest, "g/a.pdf", b"same")
    put(ocfg.orig_src, "g/a.pdf", b"same")
    r = two_rounds(replace(ocfg, orig_delete=True))
    assert r.same == ["g/a.pdf"] and r.moved == ["g/a.pdf"] and not r.copied
    assert len(receipts(ocfg)) == 1


def test_existing_receipt_line_is_not_duplicated_and_missing_newline_is_fixed(ocfg):
    """收據已經有這一筆(寫完收據、刪檔前當掉):不重寫;上一行沒換行結尾先補,兩行不黏在一起。"""
    data = b"x"
    sha = hashlib.sha256(data).hexdigest()
    other = originals.receipt_line("h/old.pdf", "0" * 64, 1)
    (ocfg.orig_src / originals.RECEIPT).write_text(other, encoding="utf-8")   # 沒換行結尾
    put(ocfg.orig_src, "g/a.pdf", data)
    c = replace(ocfg, orig_delete=True)
    two_rounds(c)
    assert [r["path"] for r in receipts(c)] == ["h/old.pdf", "g/a.pdf"]
    put(c.orig_src, "g/a.pdf", data)    # 同一份又出現(假裝上次刪之前當掉)
    two_rounds(c)
    assert [(r["path"], r["sha256"]) for r in receipts(c)] == [("h/old.pdf", "0" * 64), ("g/a.pdf", sha)]
    assert not (c.orig_src / "g/a.pdf").exists()


def test_source_replaced_after_copy_is_not_deleted(ocfg, monkeypatch):
    """複製之後、刪除之前 App 重送了同名檔:來源重算對不上,不刪。"""
    p = put(ocfg.orig_src, "g/a.pdf", b"old")
    c = replace(ocfg, orig_delete=True)
    originals.sync(c)
    real = originals.copy_verified

    def copy_then_resend(*a, **kw):
        out = real(*a, **kw)
        p.write_bytes(b"new!")
        return out

    monkeypatch.setattr(originals, "copy_verified", copy_then_resend)
    r = originals.sync(c)
    assert r.copied == ["g/a.pdf"] and not r.moved and p.read_bytes() == b"new!"
    assert not receipts(c)


def test_copy_mismatch_leaves_nothing_on_mac_and_keeps_source(ocfg, monkeypatch):
    """複製後 SHA-256 對不上(複製途中被換掉、磁碟出錯):本機不留檔、不寫收據、iCloud 那份留著,下一輪再試。"""
    put(ocfg.orig_src, "g/a.pdf", b"data")
    c = replace(ocfg, orig_delete=True)
    originals.sync(c)
    real = originals.copy_verified
    monkeypatch.setattr(originals, "copy_verified", lambda src, d, name, sha: real(src, d, name, "0" * 64))
    r = originals.sync(c)
    assert r.waiting == ["g/a.pdf"] and not r.copied and not r.moved
    assert not (c.orig_dest / "g/a.pdf").exists() and not list((c.orig_dest / "g").iterdir())
    assert (c.orig_src / "g/a.pdf").exists() and not receipts(c)
    monkeypatch.setattr(originals, "copy_verified", real)
    assert originals.sync(c).moved == ["g/a.pdf"]


def test_unlistable_folder_is_logged_and_retried_not_silently_skipped(ocfg, monkeypatch, caplog):
    """列不出來的群組資料夾(手機建的、還是佔位):寫 log、算下一輪再試,其他群組照做;原件資料夾本身讀不了才警示。"""
    put(ocfg.orig_src, "ok/a.pdf")
    put(ocfg.orig_src, "bad/b.pdf")
    real_walk = os.walk

    def walk(top, onerror=None, **kw):
        for dirpath, dirnames, filenames in real_walk(top, onerror=onerror, **kw):
            if Path(dirpath).name == "bad":
                if onerror is not None:
                    onerror(OSError(11, "Resource deadlock avoided", dirpath))
                continue
            yield dirpath, dirnames, filenames

    monkeypatch.setattr(originals.os, "walk", walk)
    caplog.set_level("WARNING")
    r = two_rounds(ocfg)
    assert r.copied == ["ok/a.pdf"] and str(ocfg.orig_src / "bad") in r.waiting and not r.alerts
    assert "bad" in caplog.text

    def walk_top_fails(top, onerror=None, **kw):
        onerror(OSError(1, "Operation not permitted", str(top)))
        return iter(())

    monkeypatch.setattr(originals.os, "walk", walk_top_fails)
    assert len(originals.sync(ocfg).alerts) == 1


def test_source_swapped_after_rehash_is_not_deleted(ocfg, monkeypatch):
    """來源重算之後、刪除之前 App 剛好重送(換成新的一份):不刪。"""
    p = put(ocfg.orig_src, "g/a.pdf", b"old")
    c = replace(ocfg, orig_delete=True)
    originals.sync(c)
    real_add = originals.Receipts.add

    def add_then_resend(self, *a, **kw):
        real_add(self, *a, **kw)
        tmp = p.with_name(".new")
        tmp.write_bytes(b"new version")
        os.replace(tmp, p)

    monkeypatch.setattr(originals.Receipts, "add", add_then_resend)
    r = originals.sync(c)
    assert not r.moved and p.read_bytes() == b"new version"


def test_nfd_names_become_nfc_on_mac_and_in_receipt(ocfg):
    """iCloud 給的檔名可能是 NFD:本機與收據一律 NFC(Windows、App 比對都用 NFC)。"""
    name = "群組/" + unicodedata.normalize("NFD", "Café.pdf")
    put(ocfg.orig_src, name)
    r = two_rounds(replace(ocfg, orig_delete=True))
    assert r.moved == ["群組/Café.pdf"]
    assert "Café.pdf" in os.listdir(ocfg.orig_dest / "群組") or (ocfg.orig_dest / "群組/Café.pdf").exists()
    assert receipts(ocfg)[0]["path"] == unicodedata.normalize("NFC", "群組/Café.pdf")


def test_copy_only_mode_does_not_rehash_every_round(ocfg, monkeypatch):
    """只複製模式下檔案永遠留在 iCloud:核對過、兩邊都沒變就不再算雜湊(每 60 秒一輪)。"""
    put(ocfg.orig_src, "g/a.pdf")
    two_rounds(ocfg)
    calls: list[Path] = []
    real = originals.sha256_of
    monkeypatch.setattr(originals, "sha256_of", lambda p: calls.append(p) or real(p))
    originals.sync(ocfg)
    originals.sync(ocfg)
    assert calls == []
    (ocfg.orig_dest / "g/a.pdf").unlink()   # 本機那份被刪了:再複製一次
    assert originals.sync(ocfg).copied == ["g/a.pdf"]


@pytest.mark.parametrize("where", ["src_in_inbox", "dest_in_sync_dir", "dest_in_pending", "nested", "src_in_raw"])
def test_overlap_refuses_to_run(ocfg, tmp_path, where):
    """跟送出資料夾(收件匣)、scribe2md 同步資料夾重疊,或兩個彼此重疊 → 不啟用、警示,一份都不動。"""
    sync = tmp_path / "_ScribeSync"
    c = replace(ocfg, glossary_dir=sync, orig_delete=True)
    if where == "src_in_inbox":
        c = replace(c, orig_src=c.icloud_inbox / "Raw_Sources")
    elif where == "dest_in_sync_dir":
        c = replace(c, orig_dest=sync / "raw")
    elif where == "dest_in_pending":
        c = replace(c, orig_dest=c.pending_dir / "x")
    elif where == "nested":
        c = replace(c, orig_dest=c.orig_src / "mac")
    else:
        c = replace(c, orig_src=c.orig_dest / "phone")
    c.orig_src.mkdir(parents=True, exist_ok=True)
    c.orig_dest.mkdir(parents=True, exist_ok=True)
    put(c.orig_src, "g/a.pdf")
    r1, r2 = originals.sync(c), originals.sync(c)
    assert originals.refusal(c) and r2.alerts == [originals.refusal(c)] and r1.alerts == r2.alerts
    assert not (c.orig_dest / "g/a.pdf").exists() and (c.orig_src / "g/a.pdf").exists()


def test_dest_containing_pending_is_fine(ocfg):
    """本機原件樹包著待處理是正常的(使用者本人:Raw_Sources/_待處理)。"""
    assert ocfg.pending_dir.parent == ocfg.orig_dest
    assert originals.refusal(ocfg) is None


def test_missing_source_is_quiet_missing_dest_alerts(ocfg):
    """App 還沒送過原件:資料夾不存在,安靜略過。本機原件樹不存在才警示(不自己建根目錄)。"""
    assert originals.sync(replace(ocfg, orig_src=ocfg.orig_src / "nope")).alerts == []
    r = originals.sync(replace(ocfg, orig_dest=ocfg.orig_dest / "nope"))
    assert len(r.alerts) == 1 and not (ocfg.orig_dest / "nope").exists()


def test_collect_runs_sync_and_survives_its_errors(ocfg, monkeypatch):
    """收件那一輪結束時跑原件同步;它出錯只記警示,收件照樣完成。"""
    put(ocfg.orig_src, "g/a.pdf")
    collect_mod.collect(ocfg)
    collect_mod.collect(ocfg)
    assert (ocfg.orig_dest / "g/a.pdf").exists()

    def boom(*a, **kw):
        raise RuntimeError("壞了")

    monkeypatch.setattr(originals, "sync", boom)
    put(ocfg.icloud_inbox, "note.txt", b"hi")
    r = collect_mod.collect(ocfg)
    assert r.moved and any("原件同步出錯" in a for a in r.alerts)


def test_not_configured_does_nothing(cfg, monkeypatch):
    called: list[int] = []
    monkeypatch.setattr(originals, "sync", lambda *a, **kw: called.append(1))
    collect_mod.collect(cfg)
    assert called == [] and originals.sync is not None


def _write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "config.toml"
    p.write_text(text, encoding="utf-8")
    return p


def test_config_file_originals_section(tmp_path):
    """朋友的設定檔:[originals] icloud、raw 一起填才跑,delete 預設 false。"""
    c = Config.from_file(_write(tmp_path, GOOD), tmp_path / "state")
    assert c.orig_src is None and c.orig_dest is None and c.orig_delete is False
    c = Config.from_file(_write(tmp_path, GOOD + '[originals]\nicloud = "/tmp/o"\nraw = "/tmp/raw"\n'), tmp_path / "s")
    assert c.orig_src == Path("/tmp/o") and c.orig_dest == Path("/tmp/raw") and c.orig_delete is False
    c = Config.from_file(_write(tmp_path, GOOD + '[originals]\nicloud = "/o"\nraw = "/r"\ndelete = true\n'), tmp_path / "s")
    assert c.orig_delete is True
    for bad in ('icloud = "/o"\n', 'icloud = "/o"\nraw = "/r"\ndelete = "yes"\n', 'icloud = 3\nraw = "/r"\n',
                'icloud = "/o"\nraw = "/r"\nextra = 1\n'):
        with pytest.raises(ConfigError):
            Config.from_file(_write(tmp_path, GOOD + "[originals]\n" + bad), tmp_path / "s")


def test_owner_config_sets_delete_and_does_not_overlap():
    """使用者本人那台(owner_mac):打開刪除,兩個資料夾不跟收件匣、同步資料夾、待處理重疊。"""
    owner_mac = pytest.importorskip("wiki_feeder.owner_mac")
    c = owner_mac.config()
    assert c.orig_src is not None and c.orig_dest is not None and c.orig_delete is True
    assert c.orig_src.parts[-2:] == ("LLM_Wiki", "Raw_Sources")
    assert originals.refusal(c) is None


# --- 第二個來源:Android 的 Google 雲端硬碟(使用者 2026-12-21) ---

@pytest.fixture
def gcfg(ocfg: Config, tmp_path: Path) -> Config:
    gsrc = tmp_path / "GoogleDrive-x" / "My Drive" / "LLM_Wiki" / "Raw_Sources"
    gsrc.mkdir(parents=True)
    return replace(ocfg, orig_gdrive_src=gsrc, gdrive_inbox=tmp_path / "GoogleDrive-x" / "My Drive" / "_WikiBox")


def test_gdrive_source_copies_and_writes_receipt_in_its_own_root(gcfg):
    """Drive 那份照同一套規則:複製到同一個本機原件樹,收據寫在 **Drive 的**最上層(Android 讀它),不寫進 iCloud 那份。"""
    put(gcfg.orig_gdrive_src, "會議/2026-12-21_150000_業務週會.md", b"android")
    put(gcfg.orig_src, "合約/2026-12-21_090000_合約.pdf", b"iphone")
    c = replace(gcfg, orig_delete=True)
    r = two_rounds(c)
    assert sorted(r.moved) == ["合約/2026-12-21_090000_合約.pdf", "會議/2026-12-21_150000_業務週會.md"]
    assert (c.orig_dest / "會議/2026-12-21_150000_業務週會.md").read_bytes() == b"android"
    g = [json.loads(x) for x in (c.orig_gdrive_src / originals.RECEIPT).read_text(encoding="utf-8").splitlines()]
    assert [x["path"] for x in g] == ["會議/2026-12-21_150000_業務週會.md"]
    assert [x["path"] for x in receipts(c)] == ["合約/2026-12-21_090000_合約.pdf"]
    assert not (c.orig_gdrive_src / "會議/2026-12-21_150000_業務週會.md").exists()


def test_gdrive_only_without_icloud_works(gcfg):
    """只有 Android(沒設 iCloud 那份)也跑;預設只複製、不刪、不寫收據。"""
    c = replace(gcfg, orig_src=None)
    put(c.orig_gdrive_src, "g/a.pdf")
    r = two_rounds(c)
    assert r.copied == ["g/a.pdf"] and (c.orig_gdrive_src / "g/a.pdf").exists()
    assert not (c.orig_gdrive_src / originals.RECEIPT).exists()


def test_gdrive_streaming_placeholder_waits_and_reads_to_download(gcfg, monkeypatch, downloads):
    """Drive 桌面版的串流模式:檔案還沒下載完(佔位)不算收到;用「讀一個位元組」的方式請它下載(Drive 沒有 brctl)。"""
    p = put(gcfg.orig_gdrive_src, "g/a.pdf")
    ino = p.stat().st_ino
    monkeypatch.setattr(originals, "is_placeholder", lambda st: st.st_ino == ino)
    r1 = originals.sync(gcfg)
    r = originals.sync(gcfg)
    assert r1.waiting == r.waiting == ["g/a.pdf"] and not (gcfg.orig_dest / "g/a.pdf").exists()
    assert downloads == [p, p] and all(s.read_download for s in downloads_srcs[0])


def test_gdrive_skips_google_doc_shortcuts(gcfg):
    """Drive 的原生文件捷徑檔(.gdoc 等,沒有內容)不收。"""
    put(gcfg.orig_gdrive_src, "g/筆記.gdoc", b'{"url": "x"}')
    put(gcfg.orig_gdrive_src, "g/a.pdf")
    assert two_rounds(gcfg).copied == ["g/a.pdf"]


def test_two_sources_have_separate_state_and_collision_saved_as_suffix_2(gcfg):
    """兩個來源同一個相對路徑、內容不同:先到的放原名,後到的另存 _2;狀態照來源分開;撞到上限的警示寫明來源。"""
    put(gcfg.orig_src, "g/a.pdf", b"iphone")
    put(gcfg.orig_gdrive_src, "g/a.pdf", b"android")
    r = two_rounds(gcfg)
    assert r.copied == ["g/a.pdf", "g/a.pdf"] and r.renamed == ["g/a.pdf"] and not r.alerts
    assert (gcfg.orig_dest / "g/a.pdf").read_bytes() == b"iphone"
    assert (gcfg.orig_dest / "g/a_2.pdf").read_bytes() == b"android"
    assert "Google 雲端硬碟" in originals.conflict_alert("g/a.pdf", "Google 雲端硬碟")
    st = json.loads((gcfg.state_dir / originals.STATE_FILE).read_text(encoding="utf-8"))
    assert set(st["sources"]) == {str(gcfg.orig_src), str(gcfg.orig_gdrive_src)}


@pytest.mark.parametrize("where", ["gdrive_in_inbox", "gdrive_in_icloud_src", "gdrive_is_dest"])
def test_gdrive_overlap_refuses_everything(gcfg, where):
    """Drive 那份跟收件匣、另一個來源或本機原件樹重疊 → 整個不跑(兩個來源都不動)。"""
    c = replace(gcfg, orig_delete=True)
    if where == "gdrive_in_inbox":
        c = replace(c, orig_gdrive_src=c.gdrive_inbox / "Raw_Sources")
    elif where == "gdrive_in_icloud_src":
        c = replace(c, orig_gdrive_src=c.orig_src / "android")
    else:
        c = replace(c, orig_gdrive_src=c.orig_dest / "android")
    c.orig_gdrive_src.mkdir(parents=True, exist_ok=True)
    put(c.orig_src, "g/a.pdf")
    two = (originals.sync(c), originals.sync(c))
    assert originals.refusal(c) and two[1].alerts == [originals.refusal(c)]
    assert not (c.orig_dest / "g/a.pdf").exists()


def test_config_file_gdrive_key(tmp_path):
    c = Config.from_file(_write(tmp_path, GOOD + '[originals]\ngdrive = "/g"\nraw = "/r"\n'), tmp_path / "s")
    assert c.orig_gdrive_src == Path("/g") and c.orig_src is None and c.orig_dest == Path("/r")
    with pytest.raises(ConfigError):
        Config.from_file(_write(tmp_path, GOOD + '[originals]\ngdrive = "/g"\n'), tmp_path / "s")


def test_owner_config_has_gdrive_source_next_to_gdrive_inbox():
    owner_mac = pytest.importorskip("wiki_feeder.owner_mac")
    c = owner_mac.config()
    assert c.orig_gdrive_src is not None and c.gdrive_inbox is not None
    assert c.orig_gdrive_src.parts[-2:] == ("LLM_Wiki", "Raw_Sources")
    assert c.orig_gdrive_src.parent.parent == c.gdrive_inbox.parent
    assert originals.refusal(c) is None


def test_bad_bytes_in_the_receipt_only_spoil_that_line(ocfg):
    """收據檔裡有一段不是 UTF-8(雲端衝突、寫到一半):只壞那一行,照樣補收據、刪雲端那份(2026-12-24 程式審查:
    以前整輪丟例外、狀態沒存,兩個來源從此每份都卡在「等一輪」)。"""
    put(ocfg.orig_src, originals.RECEIPT, b'{"path":"x"\xff\xfe}\n')
    put(ocfg.orig_src, "g/a.pdf")
    r = two_rounds(replace(ocfg, orig_delete=True))
    assert r.moved == ["g/a.pdf"] and not r.alerts
    assert not (ocfg.orig_src / "g/a.pdf").exists() and (ocfg.orig_dest / "g/a.pdf").is_file()


def test_only_originals_still_refuses_an_inbox_overlap(ocfg, monkeypatch):
    """`collect --only originals` 拿掉的收件匣照樣擋:原件資料夾設在收件匣裡就不跑(2026-12-24 程式審查)。"""
    from wiki_feeder.cli import _only
    inbox = ocfg.orig_src.parent / "_WikiBox"
    inbox.mkdir()
    c = replace(ocfg, icloud_inbox=inbox, orig_dest=inbox / "raw")
    (inbox / "raw").mkdir()
    put(c.orig_src, "g/a.pdf")
    r = two_rounds(_only(c, {"originals"}))
    assert r.alerts and "重疊" in r.alerts[0] and not r.copied
    assert not (inbox / "raw" / "g").exists()


# --- App 關掉「備份原件到 iCloud」:原件隨時可能沒有收據就消失(scribe2md-ios §11.10 (133),2026-12-25) ---

@pytest.mark.parametrize("delete", [False, True])
@pytest.mark.parametrize("when", ["listed", "hashing", "copying", "copied", "receipt", "unlink"])
def test_source_deleted_by_the_app_at_any_step_is_quiet(ocfg, monkeypatch, when, delete):
    """不警示、不留半個檔、下一輪不再重試;同一輪的其他原件照常複製。"""
    c = replace(ocfg, orig_delete=delete)
    rel, other = "合約/2026-12-25_090000_合約.pdf", "會議/2026-12-25_100000_會議.md"
    src = put(c.orig_src, rel, b"x" * 1000)
    put(c.orig_src, other, b"other")
    originals.sync(c)

    def vanish() -> None:
        src.unlink(missing_ok=True)
        if src.parent.is_dir():
            src.parent.rmdir()               # App 連空掉的群組資料夾一起拿掉

    real_scan, real_sha = originals.scan, originals.sha256_of
    real_copy, real_add, real_unlink = mover.shutil.copy2, originals.Receipts.add, os.unlink
    hashed: list[Path] = []

    def scan(*a, **kw):
        out = real_scan(*a, **kw)
        if when == "listed":
            vanish()
        return out

    def sha(path):
        if path == src:
            hashed.append(path)
            if when == "hashing" or (when == "copied" and len(hashed) == 2):
                vanish()
        return real_sha(path)

    def copy2(a, b, **kw):
        if a == src and when == "copying":
            Path(b).write_bytes(b"x" * 500)  # 複製到一半
            vanish()
            raise FileNotFoundError(2, "No such file or directory", str(a))
        return real_copy(a, b, **kw)

    def add(self, *a):
        real_add(self, *a)
        if when == "receipt" and a[0] == rel:
            vanish()

    def unlink(path, *a, **kw):
        if path == src and when == "unlink" and src.exists():
            real_unlink(src)
        return real_unlink(path, *a, **kw)

    monkeypatch.setattr(originals, "scan", scan)
    monkeypatch.setattr(originals, "sha256_of", sha)
    monkeypatch.setattr(mover.shutil, "copy2", copy2)
    monkeypatch.setattr(originals.Receipts, "add", add)
    monkeypatch.setattr(originals.os, "unlink", unlink)
    r = originals.sync(c)
    assert r.alerts == [] and r.waiting == [] and other in r.copied
    monkeypatch.undo()

    got = c.orig_dest / rel
    if when in ("listed", "hashing", "copying"):
        assert not got.exists()
    else:
        assert got.read_bytes() == b"x" * 1000
    assert not list(c.orig_dest.rglob("*.partial"))
    if src.exists():                          # 只複製模式走不到刪除那幾步:現在才刪
        vanish()
    again = originals.sync(c)
    assert again == originals.OrigReport(same=again.same) and rel not in again.same
    assert got.exists() == (when not in ("listed", "hashing", "copying"))   # 已複製到本機的不跟著刪


# --- 資料夾本身還是佔位(手機第一次備份,2026-12-25 使用者碰到) ---

def _dataless(monkeypatch, *dirs: Path) -> list[Path]:
    """launchd 底下的佔位資料夾:列目錄、看它底下的路徑都回 EDEADLK;看它自己可以。"""
    locked = list(dirs)

    def check(p, listing: bool) -> None:
        if isinstance(p, (str, Path)) and any(d in Path(p).parents or (listing and d == Path(p)) for d in locked):
            raise OSError(errno.EDEADLK, "Resource deadlock avoided", str(p))

    real_scandir, real_stat = os.scandir, os.stat

    def scandir(p="."):
        check(p, True)
        return real_scandir(p)

    def fake_stat(p, *a, **kw):
        check(p, False)
        return real_stat(p, *a, **kw)

    monkeypatch.setattr(os, "scandir", scandir)
    monkeypatch.setattr(os, "stat", fake_stat)
    return locked


@pytest.mark.parametrize("level", [0, 1, 2])
def test_dataless_originals_folder_is_requested_and_recovers(ocfg, monkeypatch, downloads, level):
    """原件資料夾、或上面一兩層還是佔位:請雲端下載那一層、不警示,展開後照常複製。"""
    rel = "會議/2026-12-25_223000_會議.md"
    put(ocfg.orig_src, rel)
    target = [ocfg.orig_src, *ocfg.orig_src.parents][level]
    locked = _dataless(monkeypatch, target)
    r = originals.sync(ocfg)
    assert r.alerts == [] and downloads == [target]
    locked.clear()
    assert two_rounds(ocfg).copied == [rel]


def test_dataless_folder_that_never_downloads_alerts_once_it_is_stuck(ocfg, monkeypatch, downloads):
    """一直叫不下來要寄信,不可默默停著;文字每輪一樣(警示以全文去重)。好了就重新算。"""
    locked = _dataless(monkeypatch, ocfg.orig_src)
    rounds = [originals.sync(ocfg).alerts for _ in range(originals.BUSY_ROUNDS + 1)]
    assert not any(rounds[:-2]) and len(rounds[-2]) == 1 and rounds[-1] == rounds[-2]
    locked.clear()
    assert originals.sync(ocfg).alerts == []
    locked.append(ocfg.orig_src)
    assert originals.sync(ocfg).alerts == []


def test_one_dataless_source_does_not_stop_the_other(gcfg, monkeypatch, downloads):
    """iPhone 那邊還在下載,Android(Google 雲端硬碟)的照樣複製。"""
    put(gcfg.orig_gdrive_src, "a/b.pdf")
    _dataless(monkeypatch, gcfg.orig_src)
    assert two_rounds(gcfg).copied == ["a/b.pdf"]


def test_dataless_group_folder_is_requested(ocfg, monkeypatch, downloads):
    """群組資料夾本身是佔位:只寫 log 的話整個群組永遠不同步。其他群組照做。"""
    put(ocfg.orig_src, "a/1.pdf")
    put(ocfg.orig_src, "b/2.pdf")
    _dataless(monkeypatch, ocfg.orig_src / "a")
    assert two_rounds(ocfg).copied == ["b/2.pdf"]
    assert set(downloads) == {ocfg.orig_src / "a"}


# --- 兩個庫:收進哪個庫就放那個庫的原件樹(使用者 2026-12-27) ---

def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8").stdout


def _filing(c: Config, key: str, *rels: str, raw_line: str = "") -> None:
    """雲端 Claude 在某個庫的遠端加歸檔清單(從另一份 clone 推):本機的副本因此落後。"""
    rc = next(r for r in c.repos if r.key == key)
    cloud = rc.repo_dir.parent / f"{key}-cloud"
    with open(cloud / originals.FILING, "a", encoding="utf-8") as f:
        f.write(raw_line + "".join(json.dumps({"inbox": "_inbox/x.md", "file": r, "sha256": ""}, ensure_ascii=False) + "\n"
                                   for r in rels))
    _git(cloud, "add", "-A")
    _git(cloud, "commit", "-qm", "ingest")
    _git(cloud, "push", "-q", "origin", "master")


@pytest.fixture
def two(gcfg: Config, tmp_path: Path) -> Config:
    repos = []
    for key, raw in (("company", "FRaw_Sources"), ("personal", "Raw_Sources")):
        bare, cloud, local = tmp_path / f"{key}.git", tmp_path / f"{key}-cloud", tmp_path / f"{key}-local"
        _git(tmp_path, "init", "-q", "--bare", "-b", "master", str(bare))
        _git(tmp_path, "clone", "-q", str(bare), str(cloud))
        _git(cloud, "checkout", "-q", "-B", "master")
        (cloud / "CLAUDE.md").write_text("x", encoding="utf-8")
        _git(cloud, "add", "-A")
        _git(cloud, "commit", "-qm", "init")
        _git(cloud, "push", "-q", "origin", "master")
        _git(tmp_path, "clone", "-q", str(bare), str(local))
        (tmp_path / raw).mkdir(exist_ok=True)
        repos.append(RepoConfig(key, key, local, tmp_path / raw, ""))
    return replace(gcfg, repos=tuple(repos), orig_dest=tmp_path / "FRaw_Sources", orig_delete=True,
                   raw_roots=(tmp_path / "Raw_Sources", tmp_path / "FRaw_Sources"))


def _raw(c: Config, key: str) -> Path:
    return next(r.raw_root for r in c.repos if r.key == key)


def _age(c: Config, seconds: float) -> None:
    """把狀態裡「還不知道是哪個庫」的時間往前撥。"""
    p = c.state_dir / originals.STATE_FILE
    st = json.loads(p.read_text(encoding="utf-8"))
    for files in st["sources"].values():
        for v in files.values():
            v.update({k: v[k] - seconds for k in ("since", "tried") if k in v})
    p.write_text(json.dumps(st), encoding="utf-8")


def test_hostile_filing_line_does_not_stop_the_sync(two, monkeypatch):
    """清單是雲端照不可信內容寫的:一行上萬個 `[` 只跳過那一行;整份太大就不讀,原件留在雲端。"""
    put(two.orig_src, "g/a.pdf", b"a")
    _filing(two, "company", "g/a.pdf", raw_line="[" * 100_000 + "\n")
    monkeypatch.setattr(originals, "FILING_MAX", 1000)
    r = two_rounds(two)
    assert not r.moved and (two.orig_src / "g/a.pdf").exists()
    monkeypatch.setattr(originals, "FILING_MAX", 5 * 1024 * 1024)
    monkeypatch.setattr(originals, "FILING_RETRY", 0)
    r = originals.sync(two)
    assert r.moved == ["g/a.pdf"] and (_raw(two, "company") / "g/a.pdf").read_bytes() == b"a"


def test_original_goes_to_the_tree_of_the_repo_that_filed_it(two):
    """iCloud 與 Drive 都一樣:哪個庫的清單有它就放哪一棵;本機落後也查得到,收據照舊、工作區與 origin 都不動。"""
    put(two.orig_src, "後端/並行.md", b"personal")
    put(two.orig_src, "AI/講義.md", b"company")
    put(two.orig_gdrive_src, "後端/安卓.md", b"android")
    _filing(two, "personal", unicodedata.normalize("NFD", "後端/並行.md"), "後端/安卓.md", raw_line="壞掉的一行\n\n")
    _filing(two, "company", "AI/講義.md")
    before = [_git(r.repo_dir, "rev-parse", "HEAD", "origin/master") for r in two.repos]
    r = two_rounds(two)
    assert sorted(r.moved) == sorted(["後端/並行.md", "AI/講義.md", "後端/安卓.md"]) and not r.alerts
    company, personal = _raw(two, "company"), _raw(two, "personal")
    assert (personal / "後端/並行.md").read_bytes() == b"personal" and (personal / "後端/安卓.md").exists()
    assert (company / "AI/講義.md").read_bytes() == b"company"
    assert not (company / "後端").exists() and not (personal / "AI").exists()
    assert sorted(x["path"] for x in receipts(two)) == sorted(["後端/並行.md", "AI/講義.md"])
    assert before == [_git(r.repo_dir, "rev-parse", "HEAD", "origin/master") for r in two.repos]
    assert all(not _git(r.repo_dir, "status", "--porcelain") for r in two.repos)


@pytest.mark.parametrize("why", ["none", "both"])
def test_unknown_repo_is_left_in_the_cloud_and_alerts_only_after_a_while(two, why):
    """兩邊都沒有、兩邊都有:不猜、不複製、不寫收據、不刪;拖太久才警示(文字每輪一樣)。"""
    p = put(two.orig_src, "g/a.pdf")
    if why == "both":
        _filing(two, "company", "g/a.pdf")
        _filing(two, "personal", "g/a.pdf")
    r = two_rounds(two)
    assert r.waiting == ["g/a.pdf"] and not r.alerts and p.exists() and not receipts(two)
    assert not any((_raw(two, k) / "g").exists() for k in ("company", "personal"))
    _age(two, originals.FILING_ALERT_AFTER)
    a, b = originals.sync(two), originals.sync(two)
    assert len(a.alerts) == 1 and a.alerts == b.alerts and "g/a.pdf" in a.alerts[0] and p.exists()


def test_unknown_repo_is_retried_later_not_every_round(two, monkeypatch):
    """還不知道是哪個庫的,隔一段時間才再抓清單(不是每 60 秒連一次 GitHub);清單補上就放好。"""
    put(two.orig_src, "g/a.pdf")
    two_rounds(two)
    _filing(two, "personal", "g/a.pdf")
    calls: list = []
    real = originals.run_net
    monkeypatch.setattr(originals, "run_net", lambda *a, **k: (calls.append(a), real(*a, **k))[1])
    assert originals.sync(two).waiting == ["g/a.pdf"] and not calls
    _age(two, originals.FILING_RETRY)
    assert originals.sync(two).moved == ["g/a.pdf"] and calls
    assert (_raw(two, "personal") / "g/a.pdf").exists()


def test_copying_it_by_hand_settles_an_unknown_repo(two):
    """人照警示自己複製到其中一棵:內容一樣就接手(留收據、刪雲端那份);內容不同不算。"""
    p = put(two.orig_src, "g/a.pdf")
    put(_raw(two, "company"), "g/a.pdf", b"other")
    two_rounds(two)
    assert p.exists()
    put(_raw(two, "personal"), "g/a.pdf")
    assert originals.sync(two).moved == ["g/a.pdf"] and not p.exists()
    assert (_raw(two, "company") / "g/a.pdf").read_bytes() == b"other"


@pytest.mark.parametrize("err, alerts", [("fatal: Could not resolve host: github.com", 0), ("fatal: denied", 1)])
def test_unreadable_list_waits_even_when_the_other_repo_has_it(two, monkeypatch, err, alerts):
    """有一個庫的清單抓不到就不判斷(只看到一個庫有,不代表另一個沒有);斷網不警示,其他原因拖太久才警示。"""
    p = put(two.orig_src, "g/a.pdf")
    _filing(two, "company", "g/a.pdf")
    real = originals.run_net

    def net(cmd, timeout, **kw):
        if "fetch" in cmd and kw["cwd"] == two.repos[1].repo_dir:
            return subprocess.CompletedProcess(cmd, 128, "", err)
        return real(cmd, timeout, **kw)
    monkeypatch.setattr(originals, "run_net", net)
    assert not two_rounds(two).alerts
    _age(two, originals.FILING_ALERT_AFTER)
    originals.sync(two)
    r = originals.sync(two)
    assert r.waiting == ["g/a.pdf"] and p.exists() and not receipts(two) and len(r.alerts) == alerts


def test_single_repo_never_looks_at_the_list(two, monkeypatch):
    """朋友只有一個庫:照舊放 orig_dest,不讀清單、不連網。"""
    monkeypatch.setattr(originals, "run_net", lambda *a, **k: pytest.fail("單庫不該連網"))
    c = replace(two, repos=two.repos[:1])
    put(c.orig_src, "g/a.pdf")
    assert two_rounds(c).moved == ["g/a.pdf"] and (c.orig_dest / "g/a.pdf").exists()


def test_every_tree_is_checked_before_running(two):
    """每一棵可能的落點都要過重疊檢查、都要在:只看 orig_dest 的話另一棵在收件匣裡也照放。"""
    company, personal = two.repos
    bad = replace(two, repos=(company, replace(personal, raw_root=two.icloud_inbox / "raw")))
    assert originals.refusal(two) is None and originals.refusal(bad)
    gone = replace(two, repos=(company, replace(personal, raw_root=personal.raw_root / "nope")))
    put(two.orig_src, "g/a.pdf")
    assert len(originals.sync(gone).alerts) == 1


def test_copy_only_with_two_repos_does_not_refetch_once_placed(two, monkeypatch):
    """只複製模式:放好之後每輪略過,不再抓清單、不再複製。"""
    c = replace(two, orig_delete=False)
    put(c.orig_src, "g/a.pdf")
    _filing(c, "personal", "g/a.pdf")
    assert two_rounds(c).copied == ["g/a.pdf"]
    monkeypatch.setattr(originals, "run_net", lambda *a, **k: pytest.fail("放好了不該再連網"))
    r = originals.sync(c)
    assert not r.copied and not r.waiting and (c.orig_src / "g/a.pdf").exists()


# -- 手機送公事庫、雲端同一趟也寫了個人庫:原件複製一份到頁面寫的位置(rawcopy.py,§5.17) ----------------------

NOTE = "2026-12-27_223904_趨勢分析.md"


def _page(c: Config, text: str) -> None:
    """雲端 Claude 在個人庫推一頁。"""
    cloud = c.repos[1].repo_dir.parent / "personal-cloud"
    (cloud / "Wiki_Pages" / "投資").mkdir(parents=True, exist_ok=True)
    (cloud / "Wiki_Pages" / "投資" / "123法則.md").write_text(text, encoding="utf-8")
    _git(cloud, "add", "-A")
    _git(cloud, "commit", "-qm", "page")
    _git(cloud, "push", "-q", "origin", "master")


def _inbox(c: Config, stem: str, text: str) -> None:
    """手機送進公事庫、處理完刪掉的辨識文字(留在 git 歷史)。"""
    cloud = c.repos[0].repo_dir.parent / "company-cloud"
    (cloud / "_inbox").mkdir(exist_ok=True)
    f = cloud / "_inbox" / f"{stem}.md"
    f.write_text(text, encoding="utf-8")
    _git(cloud, "add", "-A")
    _git(cloud, "commit", "-qm", "Notetaker")
    f.unlink()
    _git(cloud, "add", "-A")
    _git(cloud, "commit", "-qm", "done")
    _git(cloud, "push", "-q", "origin", "master")


@pytest.fixture
def cited(two: Config) -> Config:
    (_raw(two, "personal") / "投資").mkdir()
    return replace(two, backfill_forbidden=("甲公司",))


def test_phone_original_is_copied_where_the_personal_page_cites_it(cited):
    put(cited.orig_src, f"AI/{NOTE}", "影片旁白".encode())
    _filing(cited, "company", f"AI/{NOTE}")
    _page(cited, f"> **來源**:`Raw_Sources\\投資\\{NOTE}`(待複製)\n")
    r = two_rounds(cited)
    assert not r.alerts
    assert (_raw(cited, "personal") / "投資" / NOTE).read_text(encoding="utf-8") == "影片旁白"
    assert (_raw(cited, "company") / "AI" / NOTE).exists()
    assert json.loads((cited.state_dir / originals.STATE_FILE).read_text(encoding="utf-8"))["copies"] == {}


def test_page_pushed_later_is_picked_up_and_unrelated_ones_expire(cited, monkeypatch):
    """兩個庫分開推,個人庫那頁常晚幾分鐘:原件先到也要補得到;一直沒有頁寫它就不再找。"""
    from wiki_feeder import rawcopy
    put(cited.orig_src, f"AI/{NOTE}", "影片旁白".encode())
    put(cited.orig_src, "AI/會議.md", "開會".encode())
    _filing(cited, "company", f"AI/{NOTE}", "AI/會議.md")
    two_rounds(cited)
    assert not (_raw(cited, "personal") / "投資" / NOTE).exists()
    _page(cited, f"`Raw_Sources\\投資\\{NOTE}`\n")
    originals.sync(cited)                                             # 還沒到下一次:不連網
    assert not (_raw(cited, "personal") / "投資" / NOTE).exists()
    monkeypatch.setattr(rawcopy, "RETRY", 0)
    monkeypatch.setattr(rawcopy, "GIVE_UP", 0)
    assert not originals.sync(cited).alerts
    assert (_raw(cited, "personal") / "投資" / NOTE).exists()
    assert json.loads((cited.state_dir / originals.STATE_FILE).read_text(encoding="utf-8"))["copies"] == {}


@pytest.mark.parametrize("name,inbox,copied", [("g.pdf", "公開講義", True), ("g.pdf", "甲公司報價", False), ("g.pdf", None, False)])
def test_phone_pdf_is_checked_by_its_inbox_text(cited, name, inbox, copied):
    """PDF、照片在這台沒有文字:用手機送的辨識文字(git 歷史)查;提到公司或查不到就不複製、寄信講清楚。"""
    put(cited.orig_src, f"AI/{name}", b"%PDF")
    if inbox is not None:
        _inbox(cited, "g", inbox)
    _filing(cited, "company", f"AI/{name}")
    _page(cited, f"`Raw_Sources\\投資\\{name}`\n")
    r = two_rounds(cited)
    assert (_raw(cited, "personal") / "投資" / name).exists() is copied
    assert bool(r.alerts) is not copied
    if not copied:
        assert "原件沒有複製過去" in r.alerts[0]


def test_offline_while_looking_for_pages_does_not_lose_the_original(cited, monkeypatch):
    from wiki_feeder import rawcopy
    put(cited.orig_src, f"AI/{NOTE}", b"x")
    _filing(cited, "company", f"AI/{NOTE}")
    monkeypatch.setattr(rawcopy, "catch_up", lambda *a: (_ for _ in ()).throw(OSError("Could not resolve host")))
    r = two_rounds(cited)
    assert r.moved == [f"AI/{NOTE}"] and not r.alerts
    st = json.loads((cited.state_dir / originals.STATE_FILE).read_text(encoding="utf-8"))
    assert list(st["copies"]) == [f"AI/{NOTE}"]


FAILED_OCR = "---\nlossy_kinds: [ocr_failed]\n---\n\n# 照片\n\n〔這張照片的文字沒有辨識出來〕\n"


def test_phone_photo_without_recognised_text_is_not_copied(cited):
    """辨識失敗時手機照樣送一份只有標題與註記的 md:不是「查過、沒有公司字眼」。"""
    put(cited.orig_src, "AI/g.jpg", b"jpg")
    _inbox(cited, "g", FAILED_OCR)
    _filing(cited, "company", "AI/g.jpg")
    _page(cited, "`Raw_Sources\\投資\\g.jpg`\n")
    r = two_rounds(cited)
    assert not (_raw(cited, "personal") / "投資" / "g.jpg").exists()
    assert len(r.alerts) == 1 and "沒有文字可以檢查" in r.alerts[0]


@pytest.mark.parametrize("page,why", [
    (f"`Raw_Sources\\沒有的群組\\{NOTE}`", "那個位置不能放"),
    ("".join(f"`Raw_Sources\\投資\\d{i}\\{NOTE}`\n" for i in range(50)), "一次寫了 50 個")])
def test_unusable_or_many_places_get_one_alert_and_no_copies(cited, page, why):
    """頁面是照不可信的內容寫的:寫幾個位置就複製幾份的話,一份大錄音能塞滿磁碟。"""
    put(cited.orig_src, f"AI/{NOTE}", "旁白".encode())
    _filing(cited, "company", f"AI/{NOTE}")
    _page(cited, page)
    r = two_rounds(cited)
    assert not list(_raw(cited, "personal").rglob(NOTE))
    assert len(r.alerts) == 1 and why in r.alerts[0] and len(r.alerts[0]) < 1000


def test_one_failing_original_does_not_lose_the_others(cited, monkeypatch):
    """一份查 git 出錯:它留著下次再試,別份照樣複製、警示照樣寄。"""
    for n in ("a.md", "b.md", "c.md"):
        put(cited.orig_src, f"AI/{n}", ("甲公司" if n == "a.md" else "公開").encode())
    _filing(cited, "company", "AI/a.md", "AI/b.md", "AI/c.md")
    _page(cited, "".join(f"`Raw_Sources\\投資\\{n}`\n" for n in ("a.md", "b.md", "c.md")))
    real = originals.Filing.git

    def git(self, rc, *args):
        if args[0] == "grep" and "b.md" in args:
            raise OSError("timeout")
        return real(self, rc, *args)
    monkeypatch.setattr(originals.Filing, "git", git)
    r = two_rounds(cited)
    assert len(r.alerts) == 1 and "a.md" in r.alerts[0]
    assert [p.name for p in _raw(cited, "personal").rglob("*.md")] == ["c.md"]
    state = json.loads((cited.state_dir / originals.STATE_FILE).read_text(encoding="utf-8"))
    assert list(state["copies"]) == ["AI/b.md"]


def test_waiting_list_is_saved_before_the_cloud_copy_is_deleted(cited, monkeypatch):
    """刪掉雲端那份之後、狀態存檔之前斷電:再也沒人記得要複製它。"""
    put(cited.orig_src, f"AI/{NOTE}", b"x")
    _filing(cited, "company", f"AI/{NOTE}")
    seen = []
    monkeypatch.setattr(originals, "_move_out", lambda *a: seen.append(
        list(json.loads((cited.state_dir / originals.STATE_FILE).read_text(encoding="utf-8"))["copies"])))
    two_rounds(cited)
    assert seen and seen[0] == [f"AI/{NOTE}"]
