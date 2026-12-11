"""知識庫規則異動提醒:兩庫的 CLAUDE.md 有新 commit,就在下一封摘要信提醒「wiki-feeder 的限制可能要跟著改」。

2026-12-06 個人庫 CLAUDE.md 改成「每次攝入就畫 SVG 示意圖」,wiki-feeder 回填只收 .md,判成純個人的那筆連三次
被退回、停止重試才被發現(使用者 2026-12-06 要的:「在攝入失敗之前先發現」)。

- 每小時 fetch 一次兩庫的遠端,看 origin/<分支> 上最後一個動到 CLAUDE.md(含子資料夾的)的 commit。
  不靠攝入那一輪:兩庫只在有待攝入的檔時才同步,那樣偵測跟失敗在同一輪,提醒不會比失敗早;
- 第一次只記基準、不提醒;fetch 失敗(斷網、別人正在用 git)就這輪不看,不寫警示;
- 不算警示(主旨不加 🚨、不全文去重),跟名詞對照表的新分組一樣附在下一封信、信寄到才算提過;只有規則異動、
  沒有攝入時也寄一封;
- 只看 CLAUDE.md:個人庫的 memory/ 多半是個別經驗筆記,一起看的話每週好幾封;
- 只有使用者本人的設定打開(rules_watch);朋友的知識庫規則改了,也沒有 wiki-feeder 要跟著改。
"""
from __future__ import annotations

import json
import logging
import os

from .config import Config, RepoConfig
from .i18n import L
from .proc import NET_TIMEOUT, run_net

log = logging.getLogger(__name__)

CHECK_EVERY = 3600                          # 秒:多久 fetch 一次遠端
WATCH_PATHS = ("CLAUDE.md", "*/CLAUDE.md")   # git pathspec:* 跨資料夾,子資料夾的 CLAUDE.md 也算


def _state(cfg: Config) -> dict:
    try:
        return json.loads(cfg.rules_watch_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(cfg: Config, state: dict) -> None:
    cfg.rules_watch_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def _git(rc: RepoConfig, *args: str) -> str | None:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = run_net(["git", "-c", "core.quotePath=false", *args], NET_TIMEOUT, cwd=rc.repo_dir, text=True, env=env)
    return r.stdout.strip() if r.returncode == 0 else None


def check(cfg: Config, now: float) -> None:
    """一輪攝入結束時叫;距上次不到 CHECK_EVERY 就不做。新 commit 記進 pending,等 post_summary 附進信裡。"""
    if not cfg.rules_watch:
        return
    state = _state(cfg)
    if "checked" in state and now - float(state["checked"]) < CHECK_EVERY:
        return   # 從沒查過的(剛裝好)馬上記基準
    state["checked"] = now
    seen: dict[str, str] = state.setdefault("seen", {})
    pending: dict[str, list[str]] = state.setdefault("pending", {})
    for rc in cfg.repos:
        if _git(rc, "fetch", "-q", "origin", rc.branch) is None:
            continue
        head = _git(rc, "log", "-1", "--format=%H", f"origin/{rc.branch}", "--", *WATCH_PATHS)
        if not head:
            continue
        old = seen.get(rc.key)
        seen[rc.key] = head
        if old is None or old == head:
            continue   # 第一次只記基準
        lines = _git(rc, "log", "--format=%h %ad %s", "--date=short", f"{old}..{head}", "--", *WATCH_PATHS)
        if not lines:   # 舊的那個 commit 不在了(歷史改寫):只列最新那一個
            lines = _git(rc, "log", "-1", "--format=%h %ad %s", "--date=short", head) or head[:7]
        pending[rc.key] = pending.get(rc.key, []) + [x for x in lines.splitlines() if x.strip()]
        log.info(L("%s 的 CLAUDE.md 有新 commit,下一封摘要信提醒"), rc.repo_dir.name)
    _save(cfg, state)


def pending(cfg: Config) -> dict[str, list[str]]:
    """還沒在信裡提過的規則異動:庫的 key → commit 行(一行一個)。"""
    if not cfg.rules_watch:
        return {}
    return {k: v for k, v in _state(cfg).get("pending", {}).items() if v}


def mark_notified(cfg: Config) -> None:
    state = _state(cfg)
    state["pending"] = {}
    _save(cfg, state)


def summary_lines(cfg: Config, items: dict[str, list[str]]) -> list[str]:
    out = [L("### 知識庫規則異動")]
    for rc in cfg.repos:
        if rc.key not in items:
            continue
        kind = L("個人庫") if rc.key == cfg.backfill_repo and cfg.has_backfill else L("公事庫")
        out.append(L("- {kind} {repo} 的 CLAUDE.md 改了:", kind=kind, repo=rc.repo_dir.name))
        out += [f"  - {x}" for x in items[rc.key]]
    out.append(L("- wiki-feeder 對攝入有固定的限制:回填個人庫只收 Wiki_Pages/ 底下的 .md 與 images/<頁名>/ 裡的 .svg,"
                 "攝入只能用開放的那幾個指令(`wiki-feeder tool-gaps` 列還缺的)。新規則要產別種檔案、放到別的地方,"
                 "或要跑沒開放的指令,攝入會被退回或寫成「未驗」:跟 Claude 說「對照新規則檢查 wiki-feeder」"))
    return out
