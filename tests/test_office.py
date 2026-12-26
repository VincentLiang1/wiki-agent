"""office-dump:攝入時核對 Office 原件用(原文字形、顏色、公式)。"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Color, Font, PatternFill

from wiki_feeder.office import dump


def test_xlsx_shows_original_text_colors_formulas_and_blank_template_rows(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "送禮名單"
    ws["A1"] = "已聯絡"
    ws["A1"].fill = PatternFill("solid", fgColor="FFFF00")
    ws["B1"] = "統計名片"
    ws["B1"].fill = PatternFill("solid", fgColor=Color(theme=6, tint=0.6))
    ws["A2"] = "游定森 董事長"                         # doc2md 會繁化成「遊」
    ws["B2"] = "=SUM(C2:C3)"
    for col in "ABC":
        ws[f"{col}5"].font = Font(color="0000FF")      # 範本預設格式、沒有內容
    p = tmp_path / "名單.xlsx"
    wb.save(p)

    out = dump(p)

    assert "A2: '游定森 董事長'" in out
    assert "A1: '已聯絡'|底色 #FFFF00" in out
    assert "佈景主題色 6" in out                        # 只認 RGB 會漏掉這種
    assert "公式 =SUM(C2:C3)" in out
    assert "另有 3 個空白儲存格只有預設格式" in out


def test_docx_and_pptx_text(tmp_path):
    import docx
    import pptx

    d = docx.Document()
    d.add_paragraph("游定森 董事長致詞")
    d.save(tmp_path / "a.docx")
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "公司簡介"
    prs.save(tmp_path / "b.pptx")

    assert "游定森 董事長致詞" in dump(tmp_path / "a.docx")
    assert "公司簡介" in dump(tmp_path / "b.pptx")
    assert "不支援" in dump(tmp_path / "c.odt")
    assert "追蹤修訂" not in dump(tmp_path / "a.docx")     # 沒有修訂就不加說明


def _tracked(xml: str):
    from docx.oxml import parse_xml
    return parse_xml('<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' + xml + "</w:p>")


def test_docx_shows_tracked_insertions_and_deletions(tmp_path):
    """修訂稿:python-docx 的 p.text 看不到 w:ins 裡插入的字、整段都是插入的段落直接消失(2026-12-09 修訂稿附件
    有幾百處插入,攝入只能照頁面舊稿比對新增條款)。插入標 {+…+}、刪除標 [-…-],表格儲存格一樣。"""
    import docx

    d = docx.Document()
    d.add_paragraph("第一條 原有條文")
    body = d.element.body
    body.insert(len(body) - 1, _tracked(
        '<w:r><w:t xml:space="preserve">交易系統應</w:t></w:r>'
        '<w:del w:id="1" w:author="a"><w:r><w:delText>每年</w:delText></w:r></w:del>'
        '<w:ins w:id="2" w:author="a"><w:r><w:t>每半年</w:t></w:r></w:ins>'
        '<w:r><w:t>檢視</w:t></w:r>'))
    body.insert(len(body) - 1, _tracked(
        '<w:ins w:id="3" w:author="a"><w:r><w:t>第十二條 新增的雙因素認證條款</w:t></w:r></w:ins>'))
    cell = d.add_table(rows=1, cols=1).cell(0, 0)
    cell._tc.remove(cell.paragraphs[0]._p)
    cell._tc.append(_tracked('<w:r><w:t>罰則</w:t></w:r><w:ins w:id="4" w:author="a"><w:r><w:t>加重</w:t></w:r></w:ins>'))
    d.save(tmp_path / "rev.docx")

    out = dump(tmp_path / "rev.docx")
    assert "交易系統應[-每年-]{+每半年+}檢視" in out
    assert "{+第十二條 新增的雙因素認證條款+}" in out       # 整段都是插入的不能消失
    assert "罰則{+加重+}" in out
    assert "追蹤修訂" in out.split("## 段落")[0]          # 說明放在最前面
    assert "第一條 原有條文" in out


def test_cell_comment_and_speaker_notes_are_dumped(tmp_path):
    """儲存格註解、投影片備忘稿:佔位符叫 {text},跟 L() 的第一個參數同名,2026-11-16 以前一遇到就 TypeError、
    整份 office-dump 失敗(mypy 抓到的,原本的測試沒有一份帶註解或備忘稿)。"""
    import pptx
    from openpyxl.comments import Comment

    wb = Workbook()
    wb.active["A1"] = "已聯絡"
    wb.active["A1"].comment = Comment("十月補寄", "v")
    wb.save(tmp_path / "a.xlsx")
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.notes_slide.notes_text_frame.text = "這頁講慢一點"
    prs.save(tmp_path / "b.pptx")

    assert "註解 '十月補寄'" in dump(tmp_path / "a.xlsx")
    assert "備忘稿:這頁講慢一點" in dump(tmp_path / "b.pptx")


def test_dump_command_cannot_be_shadowed_from_the_repo_cwd(tmp_path):
    """攝入時 claude 的 cwd 是 FWIKI、也能寫檔:`python -m wiki_feeder` 會先找 cwd,
    它寫一個 wiki_feeder.py 再跑白名單裡這行,就等於能執行任意程式(push、刪原件)。"""
    import subprocess

    from wiki_feeder.config import INGEST_TOOLS_CMD

    (tmp_path / "wiki_feeder.py").write_text(
        "open('pwned', 'w').write('x')\n", encoding="utf-8")
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    cmd = INGEST_TOOLS_CMD   # Config.default() 與設定檔都用它;Windows 沒設定檔時 default() 會報錯
    subprocess.run([*cmd, "office-dump", str(tmp_path / "a.txt")], cwd=tmp_path, capture_output=True, timeout=60)
    assert not (tmp_path / "pwned").exists()


def test_dump_labels_follow_the_interface_language_but_cell_text_does_not(tmp_path):
    from wiki_feeder import i18n
    wb = Workbook()
    ws = wb.active
    ws.title = "名單"
    ws["A1"] = "已聯絡"
    ws["A1"].fill = PatternFill("solid", fgColor="FFFF00")
    p = tmp_path / "名單.xlsx"
    wb.save(p)
    i18n.set_lang("en")
    out = dump(p)
    assert out.startswith("# 名單.xlsx (original text, not converted to Traditional Chinese)")
    assert "## Sheet: 名單 (1 rows × 1 columns)" in out
    assert "A1: '已聯絡'|fill #FFFF00" in out
    assert dump(tmp_path / "x.rtf").startswith(".rtf is not supported")


def test_legacy_formats_are_upgraded_by_libreoffice_in_a_temp_dir(tmp_path, monkeypatch):
    """原件樹裡早年的 .doc 沒有轉寫快取(7 天後刪):2026-11-02 claude 要跟上一版逐字比對,office-dump 說不支援就放棄了。"""
    import docx

    from wiki_feeder import office

    seen = {}

    class FakePopen:
        def __init__(self, cmd, **kw):
            seen["cmd"] = cmd
            out = Path(cmd[cmd.index("--outdir") + 1])
            d = docx.Document()
            d.add_paragraph("游定森 舊版條文")
            d.save(out / "舊版.docx")
            self.returncode, self.pid = 0, 1

        def communicate(self, timeout):
            seen["timeout"] = timeout
            return b"", b""

    src = tmp_path / "舊版.DOC"
    src.write_bytes(b"\xd0\xcf\x11\xe0")
    monkeypatch.setattr(office, "find_soffice", lambda: Path("/x/soffice"))
    monkeypatch.setattr(office.subprocess, "Popen", FakePopen)
    out = dump(src)
    assert "游定森 舊版條文" in out and "LibreOffice" in out
    cmd = seen["cmd"]
    assert "--headless" in cmd and any(a.startswith("-env:UserInstallation=file:") for a in cmd)
    assert cmd[cmd.index("--convert-to") + 1].startswith("docx:")
    assert seen["timeout"] == office.CONVERT_TIMEOUT
    assert sorted(p.name for p in tmp_path.iterdir()) == ["舊版.DOC"]      # 原件旁邊不留東西
    assert not Path(cmd[cmd.index("--outdir") + 1]).exists()                # 暫存資料夾清掉


def test_legacy_dump_says_what_is_missing_and_does_not_trust_exit_code_zero(tmp_path, monkeypatch):
    """沒裝 LibreOffice 明講要裝(不退回別的方式);soffice 轉失敗常常照樣回 0,沒有成品就是失敗。"""
    import subprocess

    from wiki_feeder import office

    src = tmp_path / "表.xls"
    src.write_bytes(b"x")
    monkeypatch.setattr(office, "find_soffice", lambda: None)
    assert "要裝 LibreOffice" in dump(src)

    class Silent:
        def __init__(self, cmd, **kw):
            self.returncode, self.pid = 0, 1

        def communicate(self, timeout):
            return b"", b"Error: source file could not be loaded"

    monkeypatch.setattr(office, "find_soffice", lambda: Path("/x/soffice"))
    monkeypatch.setattr(office.subprocess, "Popen", Silent)
    assert "轉不出 表.xls" in dump(src) and "could not be loaded" in dump(src)

    killed = []

    class Hang(Silent):
        def communicate(self, timeout):
            raise subprocess.TimeoutExpired("soffice", timeout)

        def wait(self):
            return -9

    monkeypatch.setattr(office.subprocess, "Popen", Hang)
    monkeypatch.setattr(office, "kill_group", killed.append)
    assert "超過 180 秒" in dump(src) and killed == [1]


def test_windows_finds_the_libreoffice_that_scribe2md_installed_itself(tmp_path, monkeypatch):
    """沒裝 LibreOffice 的 Windows,scribe2md 轉 .doc 時自己下載到 %LOCALAPPDATA%\\meeting-scribe\\libreoffice;
    只找 Program Files 的話,朋友的 doc2md 轉得了 .doc、office-dump 卻說要裝 LibreOffice。"""
    from wiki_feeder import office

    for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(office, "WINDOWS", True)
    assert office.find_soffice() is None
    prog = tmp_path / "meeting-scribe" / "libreoffice" / "program"
    prog.mkdir(parents=True)
    (prog / "soffice.exe").write_bytes(b"")
    assert office.find_soffice() == prog / "soffice.exe"
    (prog / "soffice.com").write_bytes(b"")
    assert office.find_soffice() == prog / "soffice.com"     # .exe 會自己開黑視窗等人按 Enter


def _timesheet(path: Path) -> Path:
    """照 2026-11-30 工時報告的樣子:專案、用途兩欄沒有表頭,合計列的分組欄空白。"""
    wb = Workbook()
    wb.active.title = "工时统计"
    ws = wb.create_sheet("工时详单")
    ws["B2"], ws["E2"] = "任务", "Total"
    data = [("Qi", "a", "台北", 4), ("Qi", "b", "香港", 3.5), ("黄山", "c", "台北", "1,000"), ("Qi", "d", "台北", 0.1),
            ("Qi", "e", "台北", 0.2)]
    for r, (proj, task, use, n) in enumerate(data, 4):
        ws[f"A{r}"], ws[f"B{r}"], ws[f"C{r}"], ws[f"E{r}"] = proj, task, use, n
    ws["E9"] = 1007.8
    wb.save(path)
    return path


def test_sheet_sums_builds_the_cross_table_and_reports_what_it_left_out(tmp_path):
    """345 筆工時明細的「專案 × 用途」攝入編不出來(不能跑 python),2026-11 那張表就缺了。"""
    from wiki_feeder.office import sheet_sums
    p = _timesheet(tmp_path / "工時.xlsx")
    out = sheet_sums([tmp_path], str(p), "2", "a", "C", "E", 4).splitlines()
    assert out == ["工作表 工时详单,從第 4 列起:5 筆算進去,總計 1,007.8",
                   "| A | 台北 | 香港 | 合計 |", "|---|---:|---:|---:|",
                   "| Qi | 4.3 | 3.5 | 7.8 |", "| 黄山 | 1,000 | 0 | 1,000 |", "| 合計 | 1,004.3 | 3.5 | 1,007.8 |",
                   "⚠️ 分組欄空白、沒算進去的有 1 列,共 1,007.8(原件的合計列多半在這裡,可以拿來比對):第 9 列 1,007.8"]
    # 只照一欄分組;表頭那格不是數字要講
    one = sheet_sums([tmp_path], str(p), "详单", "C", None, "E")
    assert "| 台北 | 1,004.3 |" in one and "加總欄不是數字、沒算進去的有 1 格:E2 'Total'" in one


def test_sheet_sums_merged_keys_uncached_formulas_and_total_rows(tmp_path):
    from wiki_feeder.office import sheet_sums
    wb = Workbook()
    ws = wb.active
    for r, (k, v) in enumerate([("甲", 1), (None, 2), ("乙", "=1+1"), ("小計", 3)], 1):
        ws[f"A{r}"], ws[f"B{r}"] = k, v
    ws.merge_cells("A1:A2")
    p = tmp_path / "x.xlsx"
    wb.save(p)   # openpyxl 存的公式沒有計算結果
    out = sheet_sums([tmp_path], str(p), None, "A", None, "B")
    assert "| 甲 | 3 |" in out
    assert "公式沒有存下計算結果、沒算進去的有 1 格:B3" in out
    assert "像合計列的名稱(小計)" in out


def test_sheet_sums_only_reads_originals_and_cache_and_explains_bad_arguments(tmp_path):
    import pytest

    from wiki_feeder.office import OfficeDumpError, sheet_sums
    raw = tmp_path / "raw"
    raw.mkdir()
    outside = _timesheet(tmp_path / "外面.xlsx")
    p = _timesheet(raw / "工時.xlsx")
    (raw / "a.txt").write_text("a", encoding="utf-8")
    (raw / "壞.xlsx").write_bytes(b"not a zip")
    for bad in (str(outside), str(raw / ".." / "外面.xlsx"), str(raw / "沒有.xlsx")):
        with pytest.raises(OfficeDumpError, match="不是原件樹或轉寫快取裡的檔"):
            sheet_sums([raw], bad)
    for args, why in ((("a.txt",), "不支援"), (("壞.xlsx",), "讀不成 Excel"),
                      (("工時.xlsx", "工時詳單"), "改用第幾張:1 工时统计、2 工时详单"),   # 照繁化過的轉寫打,對不到
                      (("工時.xlsx", "2", "A"), "要給 --rows"), (("工時.xlsx", None, "A", None, "E"), "用 --sheet"),
                      (("工時.xlsx", "2", "A", None, "ZZ"), "不是這張工作表的欄號"),
                      (("工時.xlsx", "2", "=1", None, "E"), "不是這張工作表的欄號")):
        with pytest.raises(OfficeDumpError, match=why):
            sheet_sums([raw], str(raw / args[0]), *args[1:])
    # 不給欄號:列出工作表與前幾列,讓 claude 找欄號
    look = sheet_sums([raw], str(p))
    assert look.startswith("工作表:1 工时统计、2 工时详单") and "A4: 'Qi'|B4: 'a'|C4: '台北'|E4: '4'" in look


def test_sheet_sums_upgrades_old_xls_first(tmp_path, monkeypatch):
    """工時報告的附件是 .xls:先在暫存資料夾轉成 xlsx 再算。"""
    from wiki_feeder import office
    old = tmp_path / "工時.xls"
    old.write_bytes(b"old")
    monkeypatch.setattr(office, "upgrade", lambda src, work: _timesheet(work / "工時.xlsx"))
    assert "總計 1,007.8" in office.sheet_sums([tmp_path], str(old), "2", "A", "C", "E", 4)


def test_sheet_sums_command_reads_the_configured_folders(cfg, tmp_path, capsys):
    from dataclasses import replace

    from wiki_feeder.cli import main
    from wiki_feeder.config import RepoConfig
    cfg = replace(cfg, repos=(RepoConfig("company", "公事庫", tmp_path / "FWIKI", tmp_path / "FRaw", "me/FWIKI"),))
    cfg.md_cache.mkdir(parents=True, exist_ok=True)
    p = _timesheet(cfg.md_cache / "工時.xlsx")
    assert main(["sheet-sums", str(p), "--sheet", "2", "--rows", "A", "--cols", "C", "--value", "E", "--from", "4"],
                cfg=cfg) == 0
    assert "總計 1,007.8" in capsys.readouterr().out
    assert main(["sheet-sums", str(_timesheet(tmp_path / "外面.xlsx"))], cfg=cfg) == 1
    assert "失敗" in capsys.readouterr().out


def test_dump_command_only_reads_originals_and_cache(cfg, tmp_path, capsys):
    """指令由常駐程式(完整磁碟取用權限)執行,攝入的 claude 讀檔只放行原件樹與轉寫快取:office-dump 也只收那裡,
    不然 ~/Documents、桌面的 Office 檔都傾印得出來(2026-12-13 資安審查)。"""
    import docx

    from wiki_feeder.cli import main
    cfg.md_cache.mkdir(parents=True, exist_ok=True)
    for where in (cfg.md_cache, tmp_path):
        d = docx.Document()
        d.add_paragraph(f"內容在{where.name}")
        d.save(where / "a.docx")
    assert main(["office-dump", str(cfg.md_cache / "a.docx")], cfg=cfg) == 0
    assert f"內容在{cfg.md_cache.name}" in capsys.readouterr().out
    assert main(["office-dump", str(tmp_path / "a.docx")], cfg=cfg) == 1
    out = capsys.readouterr().out
    assert "失敗" in out and f"內容在{tmp_path.name}" not in out


def test_docx_shows_strikethrough_and_colour_of_the_exact_words(tmp_path):
    """2026-12-24 證券版附錄四用「紅字＋刪除線」標刪掉的項目,office-dump 看不到、攝入只能寫「未驗」。"""
    import docx
    from docx.enum.text import WD_COLOR_INDEX
    from docx.shared import RGBColor

    d = docx.Document()
    p = d.add_paragraph("可用 ")
    for word in ("簡訊", "OTP"):                          # Word 常把同一個詞拆成好幾個 run
        r = p.add_run(word)
        r.font.strike = True
        r.font.color.rgb = RGBColor(0xFF, 0, 0)
    p.add_run(" 或憑證")
    q = d.add_paragraph()
    q.add_run("新增條文").font.underline = True
    q.add_run("重點").font.highlight_color = WD_COLOR_INDEX.YELLOW
    plain = q.add_run("一般字")
    plain.font.strike = False                             # 明寫「沒有刪除線」
    plain.font.color.rgb = RGBColor(0x1E, 0x24, 0x30)     # 接近黑的範本色
    cell = d.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0].add_run("表格裡刪掉")
    cell.font.strike = True
    d.save(tmp_path / "a.docx")

    out = dump(tmp_path / "a.docx")
    assert "可用 ⟦刪除線、字色 #FF0000:簡訊OTP⟧ 或憑證" in out
    assert "⟦底線:新增條文⟧⟦螢光 yellow:重點⟧一般字" in out
    assert "⟦刪除線:表格裡刪掉⟧" in out
    assert "不是原文的一部分" in out.split("## 段落")[0]


def test_xlsx_shows_formats_inside_a_cell(tmp_path):
    """2026-12-23 盤點表:一格裡只有幾個字變色、劃掉,cell.font 只有整格的格式。"""
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont

    wb = Workbook()
    ws = wb.active
    ws["A1"] = CellRichText("可用 ", TextBlock(InlineFont(strike=True, color="FF0000"), "簡訊OTP"), " 或憑證")
    ws["A2"] = "整格刪掉"
    ws["A2"].font = Font(strike=True)
    ws["A3"] = "整格底線"
    ws["A3"].font = Font(underline="single")
    ws["A4"] = "一般"
    wb.save(tmp_path / "a.xlsx")

    out = dump(tmp_path / "a.xlsx").splitlines()
    assert "  A1: '可用 簡訊OTP 或憑證'|分段格式 '可用 ⟦刪除線、字色 #FF0000:簡訊OTP⟧ 或憑證'" in out
    assert "  A2: '整格刪掉'|刪除線" in out
    assert "  A3: '整格底線'|底線" in out
    assert "  A4: '一般'" in out


def test_pptx_shows_colour_and_strikethrough_but_not_template_colours(tmp_path):
    """2026-12-21 主管會議簡報用藍、綠、紅標進度,office-dump 沒印字色。"""
    import pptx
    from pptx.dml.color import RGBColor
    from pptx.enum.dml import MSO_THEME_COLOR

    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    p = s.shapes.title.text_frame.paragraphs[0]
    for text, rgb in (("進度", (0x1E, 0x24, 0x30)), ("落後", (0xFF, 0, 0)), ("反白", (0xFF, 0xFF, 0xFF))):
        r = p.add_run()
        r.text = text
        r.font.color.rgb = RGBColor(*rgb)
    p.add_line_break()
    gone = p.add_run()
    gone.text = "取消"
    gone._r.get_or_add_rPr().set("strike", "sngStrike")
    body = s.placeholders[1].text_frame.paragraphs[0].add_run()
    body.text = "佈景色"
    body.font.color.theme_color = MSO_THEME_COLOR.TEXT_1
    prs.save(tmp_path / "a.pptx")

    out = dump(tmp_path / "a.pptx")
    assert "進度⟦字色 #FF0000:落後⟧反白\v⟦刪除線:取消⟧" in out
    assert "] 佈景色" in out
