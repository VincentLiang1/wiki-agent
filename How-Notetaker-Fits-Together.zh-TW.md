# 會議助手全套服務架構

[English](How-Notetaker-Fits-Together.md) | **繁體中文** | [简体中文](How-Notetaker-Fits-Together.zh-CN.md)

**從手機上的會議助手 App 開始,加上會議助手電腦版,再由 Wiki Agent 串起來,最後做到 LLM Wiki 自動化。要多少裝多少。**

![會議助手全套服務架構,分左右兩邊。左邊是手機上的行動知識庫:會議助手 App 按「送出」,內容已轉成 md,進 GitHub 的 _inbox/;Claude Code 依你建的排程任務定時收件、整理成筆記,寫進你 GitHub 上的 LLM Wiki。右邊是電腦知識庫:會議助手電腦版按「送至 LLM Wiki」,手機也能送過來(文件送原檔),進雲端硬碟的 _WikiBox;Claude Code + Wiki Agent 每分鐘收件,把原檔轉成 md、整理成筆記,寫進你電腦上的 LLM Wiki。會議助手 App 與電腦版同步聲紋、名單。讀的時候,行動知識庫從 GitHub 下載回手機;電腦知識庫推上 GitHub,手機也能讀。會議助手電腦版也能讀](How-Notetaker-Fits-Together.zh-TW.svg)

下載會議助手 App:[iPhone(App Store)](https://apps.apple.com/tw/app/id6824144336)、[Android(Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md)。

## 行動知識庫

1. 錄音、文件、照片,在手機上轉成 md
2. 按「送出」,放上你的 GitHub
3. Claude Code 定時收件,整理進 LLM Wiki
4. 回到手機上讀、搜尋,沒網路也能看

要 GitHub 帳號與 Claude 付費帳號(Pro 以上)。收件資料夾是你 GitHub 上那個庫裡的 `_inbox/`。原件備份(可以關掉):iPhone、iPad 用 iCloud 雲碟,Android 用 Google 雲端硬碟。

## 電腦知識庫

1. 手機按「送出」,或電腦版按「送至 LLM Wiki」
2. 逐字稿送 md,手機的文件、照片送原檔
3. Wiki Agent 每分鐘收件,原檔轉成 md
4. Claude Code 整理進電腦上的 LLM Wiki
5. 在電腦版讀;推上 GitHub,手機也能讀

要一台常開的電腦,可以跟會議助手電腦版同一台。要 Claude 付費帳號(Pro 以上)。

收件資料夾 `_WikiBox` 放在雲端硬碟裡,看你用什麼送檔:iPhone、iPad 用 iCloud 雲碟(Windows 要另裝 iCloud for Windows),Android 用 Google 雲端硬碟;電腦版在 Windows 首選 OneDrive、在 Mac 首選 iCloud 雲碟(另兩個也可以)。安裝時選要收哪幾個,沒選的不看。

原檔轉成 md 靠 [Scribe2MD](Scribe2MD.zh-TW.md),Wiki Agent 的安裝程式會問要不要下載(約 1 GB,選裝)。沒裝時文件與照片由 Claude 直接讀,錄音與影片要裝了才處理。

- 會議助手電腦版:錄線上會議、轉現成錄音,Windows 與 Mac 都能免費下載。看〈[會議助手電腦版使用手冊](https://github.com/VincentLiang1/notetaker-desktop/blob/main/README.zh-TW.md)〉(開頭就是下載連結)
- Wiki Agent 介紹與安裝:[README](README.zh-TW.md)、[Mac 安裝說明](Mac-Install-Guide.zh-TW.md)、[Windows 安裝說明](Windows-Install-Guide.zh-TW.md)

---

兩條路選一條,在 App 的「設定 › 模式切換」選。沒聽過 LLM Wiki?看〈[什麼是 LLM Wiki](What-is-LLM-Wiki.zh-TW.md)〉。
