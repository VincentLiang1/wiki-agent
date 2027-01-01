# wiki-agent Mac 安裝說明

[English](Mac-Install-Guide.md) | **繁體中文** | [简体中文](Mac-Install-Guide.zh-CN.md)

照順序做,大約 30～40 分鐘(大多是等下載)。每一步都寫了「在哪裡、按什麼、會看到什麼」;畫面跟這裡寫的不一樣,就停下來把畫面拍給幫你裝的人看。

## 0. 先準備收件的雲端硬碟

手機送出的檔會先到雲端硬碟裡的收件資料夾 `_WikiBox`。用哪一個看你的手機(兩種都用就兩個都做):

- **iPhone → iCloud 雲碟**:左上角  → **系統設定** → 最上面點**你的名字** → **iCloud** → **iCloud 雲碟**,開關要是開的(和 iPhone 登入同一個 Apple 帳號);打開 **Finder**,左邊欄看得到 **iCloud 雲碟** 就對了
- **Android → Google 雲端硬碟**:到 <https://www.google.com/drive/download/> 下載安裝「Google 雲端硬碟電腦版」,登入和手機同一個 Google 帳號(macOS 問要不要允許系統延伸功能時按允許);Finder 左邊欄出現 **Google Drive** 就對了。之後在 Finder 對「我的雲端硬碟」裡的 `_WikiBox` 按右鍵 → **可離線使用**(安裝程式建好資料夾之後再做)

會議助手電腦版也可以把檔送進來:Mac 上首選 iCloud 雲碟,OneDrive、Google 雲端硬碟也可以。

## 1. 打開「終端機」

之後好幾步都要用到它:按 **⌘ + 空白鍵**(Spotlight),打 `終端機`,按 Enter。會出現一個白底(或黑底)的文字視窗,這就是終端機。**貼上指令用 ⌘V,按 Enter 執行。**

## 2. 裝 Claude Code 並登入

1. 在終端機貼上這一行,按 Enter:
   ```bash
   curl -fsSL https://claude.ai/install.sh | bash
   ```
   跑完會說安裝好了(畫面要你把某個資料夾加進 PATH 的話,照它印的那一行貼上執行)
2. 再打 `claude` 按 Enter。第一次會問主題顏色(按 Enter 就好),接著選登入方式——選 **Claude 帳號(訂閱)** 那一項,瀏覽器會自動打開 Claude 的登入頁,登入你自己的帳號、按**授權**
3. 回到終端機,看到可以打字的提示就是登入好了。打 `/exit` 按 Enter 離開

## 3. (選做)Scribe2MD(把錄音、文件轉成文字)

不裝也能用:PDF、照片、Word／Excel／PowerPoint、EPUB 這些攝入時由 Claude 直接讀(較花 token;Office 文件裡的圖讀不到)。**錄音、影片要有 Scribe2MD 才會處理**(舊版 .doc／.xls／.ppt、Outlook 的 .msg 也要):沒裝時這些檔留在待處理資料夾、摘要信每天提醒一次,之後要裝再跑一次安裝程式、問「沿用這份(不重填)?」時回 n 重填,下一輪自動處理。

**這一步不用先做什麼**:第 5 步安裝程式會問「【轉寫】要下載安裝 Scribe2MD 嗎?」,回 **y** 就從 wiki-agent 自己的發佈頁下載(約 1 GB,會顯示進度,接著自動裝好,第一次要幾分鐘)。已經在用會議助手電腦版(Notetaker Desktop,舊名 scribe2md)的,會自動找到它的轉檔引擎來用。

## 4. (可以先跳過)準備 Gmail 的應用程式密碼

摘要信要用 Gmail 寄。不想收信可以跳過,之後再雙擊一次 wiki-agent 就能補設。

1. 瀏覽器打開 <https://myaccount.google.com/security>,確認**兩步驟驗證**是開的
2. 打開 <https://myaccount.google.com/apppasswords>,名稱打 `wiki-agent`,按**建立**
3. 畫面會出現一組 16 個字母的密碼——**先留著這個畫面**,第 5 步會用到(只會顯示這一次)

## 5. 安裝 wiki-agent

1. 瀏覽器打開 <https://github.com/VincentLiang1/wiki-agent/releases/latest/download/wiki-agent-mac.zip>,會下載 **wiki-agent-mac.zip**
2. 打開「下載項目」資料夾,雙擊 zip 解壓縮,把解出來的 **wiki-agent** **拖進「應用程式」資料夾**。⚠️ 一定要先拖進去:直接在「下載項目」裡雙擊,它會請你先搬過去
3. 打開「應用程式」,**雙擊 wiki-agent**。第一次會問「“wiki-agent”是從網際網路下載的 App,確定要打開嗎?」,按**打開**
4. 會自動打開一個終端機視窗,接著照下面做

**一打開先選語言**(在裝任何東西之前;之後的畫面、問題、摘要信、警示、新建的知識庫都只用這個語言,問答不會再問一次):

```
語言 / 语言 / Language:1 繁體中文  2 简体中文  3 English(Enter = 繁體中文)
```

直接按 Enter 用電腦介面的語言(重跑安裝時是上次選的);要換就輸入編號(簡體中文 2、English 3)。

(備用方式:在終端機貼上 `curl -fsSL https://raw.githubusercontent.com/VincentLiang1/wiki-agent/main/install.sh | bash` 也能裝,問答一樣;但這樣裝的要另外把一個執行檔加進「完整磁碟取用權限」,終端機畫面會教你怎麼做。)

### 5-1. 命令列開發工具(第一次才會有)

會跳出一個視窗:「"git" 指令需要命令列開發者工具。你要現在安裝工具嗎?」

- 按 **安裝**(不要按「取得 Xcode」)→ 授權合約按 **同意** → 等進度條跑完(約 5～15 分鐘)→ 按 **完成**
- 終端機會自己接著做,不用再貼一次

接著它會自己裝 uv、把程式放到家目錄的 `wiki-agent` 資料夾、準備 Python 環境(第一次要幾分鐘)。

### 5-2. 回答問題

每一題後面都有「(直接按 Enter = …)」,**大多直接按 Enter 就好**:

| 題目 | 怎麼答 |
| --- | --- |
| 檢查 Claude Code | 自動。看到 `✓ …(已登入)` 才會繼續;說沒登入就回第 2 步 |
| 【知識庫】你已經有 LLM Wiki 了嗎? | 已經有(資料夾裡有 `CLAUDE.md`):Enter 或 `y`。還沒有:`n` |
| 【CLAUDE.md】 | (已經有才會問)程式找到的話直接 Enter;不然把知識庫資料夾(或它的 `CLAUDE.md`)從 Finder **拖進終端機視窗**再按 Enter。程式照 `CLAUDE.md` 找出原件資料夾與新檔入口(看不出來才請 Claude 讀一次,十幾秒),列出來讓你確認,對就 Enter(新檔入口用你 `CLAUDE.md` 寫的資料夾,名字不限)。你改的原件資料夾或入口跟 `CLAUDE.md` 寫的不同時會再問一次,預設用 `CLAUDE.md` 的 |
| 【知識庫】WIKI 資料夾 | (還沒有才會問)直接 Enter,問要不要建立再 Enter。`WIKI` 是知識庫本體,放規則檔 `CLAUDE.md` 與 AI 整理好的筆記;旁邊並排的 `Raw_Sources` 放原始資料。資料夾長什麼樣子見〈[什麼是 LLM Wiki](What-is-LLM-Wiki.zh-TW.md)〉的「知識庫長什麼樣子?」 |
| 【原件資料夾】 | (還沒有才會問)Enter(WIKI 旁邊的 `Raw_Sources`) |
| ⚠ ……在 iCloud 雲碟(或 OneDrive、Dropbox……)裡 | 知識庫或原件資料夾放在同步資料夾裡才會出現。**不要放在 OneDrive、iCloud 雲碟、Dropbox、Google Drive 這類同步資料夾**(含被同步的「文件」「桌面」):檔案可能只留在雲端、別台裝置同時改會冒出衝突副本,知識庫的版本紀錄被同步也會壞。直接 Enter 換一個位置(建議家目錄的 `LLMWiki`);已經有的知識庫要自己搬過去再重跑安裝。堅持要放:打 `2`,看完後果打 `yes`,版本紀錄(git)改放在這台電腦的 wiki-feeder 資料夾、不放在同步資料夾——衝突副本、只在雲端的檔不會因此消失 |
| 【收件匣】會議助手送出的檔放在雲端硬碟的收件資料夾…… | 先看它印的說明。「要收 iCloud 雲碟的檔嗎?」用 iPhone 就 Enter(找得到 iCloud 雲碟時預設要收);「要收 OneDrive／Google 雲端硬碟的檔嗎?」預設不收,用 Android 的在 Google 雲端硬碟那題打 **y**。每個要收的,資料夾 Enter(各自的 `_WikiBox`)、問「還沒有,要建立嗎?」再 Enter。可以選好幾個,至少一個;沒選的不會去看 |
| 【聲紋同步資料夾】有做安裝說明第 7 節(手機與電腦共用聲紋與名詞對照表)嗎? | 沒做第 7 節就 Enter(預設 n)。做了就 **y**,再 Enter 接受建議的 `_ScribeSync`(跟 `_WikiBox` 同一層),或貼上你建的資料夾;選到 `_WikiBox`、原件資料夾、知識庫裡面的會被擋下來重問 |
| (不用回答)「✓ 已建好 CLAUDE.md、Wiki_Pages/index.md」 | (新的知識庫才會出現)安裝程式直接寫好固定的規則檔 `CLAUDE.md` 與目錄 `index.md`,用你選的語言,不花 Claude 額度。想改規則,之後直接編輯 `CLAUDE.md` |
| 要在 CLAUDE.md 最後補上「版本紀錄由 wiki-feeder 代管」嗎? | (原本就有 `CLAUDE.md` 才會問)Enter(要)。原本的規則不會被改,只在最後加一節 |
| 【知識庫名稱】 | 摘要信上顯示的名字,Enter 或打一個你喜歡的 |
| 【轉寫】 | 已經有 Scribe2MD 會顯示「找到 Scribe2MD …」直接過。沒有會問「要下載安裝 Scribe2MD 嗎?」:回 **y** 下載(約 1 GB,會顯示進度);**直接 Enter(預設 n)跳過** |
| 【摘要信】寄件的 Gmail | 預設是你 Claude 登入的 Gmail;要用別的就打上去;不寄信就輸入 `-` |
| Gmail 的應用程式密碼 | 貼上第 4 步那 16 個字(**打字時畫面不會顯示**,貼上後直接按 Enter)。接著會寄一封測試信,手機收到就對了 |
| 讀得到收件匣嗎 | 自動。選了的每一個都看到 `可讀`(例如 `iCloud	可讀`、`Google Drive	可讀`)就對了 |
| 裝排程 | 自動。看到三行 `…:已裝好`(第三行是每 3 分鐘的簡易看門狗:某一輪卡住、排程沒在跑時寫進摘要信;也負責重啟卡住的 iCloud) |

### 5-3. 允許讀取(一定要做)

排程在背景跑,macOS 要你允許它讀收件匣所在的雲端硬碟。終端機說「準備好了按 Enter」時按 Enter:

1. 畫面會跳出「“wiki-agent”想要取用 iCloud 雲碟中的檔案」的視窗,按**允許**。這個允許也讓 wiki-agent 讀得到 iCloud 的同步狀態:它每 15 分鐘重啟一次這台 Mac 的 iCloud 同步程式(每次停幾秒)——Mac 的 iCloud 偶爾會卡住,手機傳上去了、這台卻一直沒下載,重啟才會好
2. 選了 Google 雲端硬碟或 OneDrive 的,會再跳一次「想要取用 Google Drive(或 OneDrive)中的檔案」;知識庫放在「文件」或「桌面」底下的話也會再跳一次,一樣按**允許**
3. 看到 `✓ launchd 底下讀得到收件匣` 就完成了;說讀不到的話,照「出狀況時」的「讀不到收件匣」打開開關,再試一次

最後看到 `✓ 安裝完成` 就可以關掉終端機。

## 6. 確認真的在動

1. 在 iPhone 打開 **檔案** App → **iCloud 雲碟** → **_WikiBox**,隨便丟一個檔進去(例如用「語音備忘錄」分享一段錄音、或拍一張白板照存到這裡)。用 Android 的:會議助手 App → **設定** → **送出資料夾**選 Google 雲端硬碟裡的 `_WikiBox`,再送出一場會議
2. 等幾分鐘(錄音越長越久)。在 Mac 的 Finder 打開家目錄的 `LLMWiki/WIKI/Wiki_Pages`(或你選的知識庫),會多出一頁;原檔被歸到 `Raw_Sources` 底下的主題資料夾
3. 有設摘要信的話,會收到一封「wiki-feeder 攝入摘要」

沒動靜的話看紀錄:Finder 按 **⌘ + Shift + G**,貼上 `~/Library/Application Support/wiki-feeder/logs`,打開 `feeder.log` 看最後幾行。

## 7. (選做)手機與電腦共用聲紋與名詞對照表

在 iPhone App「會議助手」、Mac 的會議助手電腦版命名過的人,另一台也認得。這是這兩個 App 的功能(會議助手電腦版到 <https://github.com/VincentLiang1/notetaker-desktop/releases/latest> 下載;第 3 節的 Scribe2MD 沒有這個功能),wiki-agent 不用設定;每一台都選**同一個 iCloud 雲碟裡的資料夾**就好。

手機 App「會議助手」下載:[iPhone(App Store)](https://apps.apple.com/tw/app/id6824144336)、[Android(Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md)。

用 Android 的:下面的 **iCloud 雲碟** 一律換成 **Google 雲端硬碟**(「我的雲端硬碟」最上層),手機選 Google 雲端硬碟裡的 `_ScribeSync`。

1. Finder 打開 **iCloud 雲碟**,在最上層新增資料夾 `_ScribeSync`(右鍵 → **新增檔案夾**)。⚠️ **不可以放在 `_WikiBox` 裡面**(那裡的檔會被送進知識庫,聲紋與真名就跟著進去)
2. 對 `_ScribeSync` 按右鍵 → **永遠保留在此裝置上**(沒有這一項就跳過)
3. Mac 打開「應用程式」裡的「**會議助手電腦版**」(Notetaker Desktop)→ **聲音→MD** → **名單與聲紋**,中間「聲紋資料管理」那欄最底下的「聲紋同步資料夾」按**選擇資料夾…**,選剛剛的 `_ScribeSync`。畫面與選資料夾視窗寫的是「OneDrive 裡的資料夾」,選 iCloud 雲碟裡的也可以;選到 `_WikiBox` 裡面(或包著它)的資料夾會被擋下來
4. 手機打開「會議助手」App → **設定** →「聲紋與名單」的**聲紋同步資料夾** → **iCloud 雲碟** → `_ScribeSync`。設定裡沒有這一項,是 App 還在「只要逐字稿」模式:到**設定 › 模式切換**選「收進 LLM Wiki」,再選「電腦知識庫」
5. 告訴 wiki-agent 這個資料夾在哪:安裝程式會問「【聲紋同步資料夾】有做安裝說明第 7 節(手機與電腦共用聲紋與名詞對照表)嗎?」,回 **y**,再接受建議的或貼上你建的資料夾。已經裝好的,照當初安裝的方式再跑一次安裝程式,問「沿用這份(不重填)?」時回 **n** 重填。設定裡還沒有這個資料夾之前,不會產生名詞對照表

設好之後,Mac 那欄底下的「上次同步」、手機的「立即同步」底下會列出另一台最後一次改動的時間。

設好之後,手機產生會議草稿時也會用到**名詞對照表**:把語音辨識聽錯的人名、公司、術語換成正確寫法。對照表不用另外維護,是你平常指正 Claude 時一點一點累積的,wiki-agent 每一輪攝入完自動放進 `_ScribeSync`,手機同步時一起帶過去(手機的**設定 › 離線 AI 會議草稿識別 › 名詞對照表**看得到)。`_ScribeSync` 要照第 1 步建在 iCloud 雲碟最上層(名字可以自己取,每台用同一個),而且要照第 5 步告訴安裝程式,wiki-agent 才會把對照表放進去。

**看到寫錯怎麼辦**:不用自己改檔。在會議頁看到人名、公司、術語寫錯,開 Claude 桌面版(打開知識庫資料夾)直接跟它說,例如:

- 「10/21 業務週會那頁的『王小明』應該是『王筱明』」
- 「昨天那場會議一直出現的『艾克米』是客戶 Acme」
- 「『林大』是林達,只有業務週會會聽錯成這樣」
- 「『張經理』那條換錯了,拿掉」

Claude 會改正頁面,同時把這條記進知識庫的名詞校正表(`memory/name-corrections.md`),之後的會議草稿與攝入就照正確寫法。兩個字的中文詞(例如「林大」)要講是哪個會議系列才會換,免得「基金」「政策」這類常用詞每場都被改掉。(安裝時有答應在 CLAUDE.md 補上「名詞校正表」那一節,Claude 才知道要記;當時沒補的話重跑一次安裝)

⚠️ wiki-agent 自動轉寫錄音時不會套用聲紋,逐字稿裡是「講者1」「講者2」。要名字的話,先在手機 App 或會議助手電腦版裡轉好、命名,再把逐字稿送進 `_WikiBox`。

## (選做)改成手機也能整理:把知識庫放上 GitHub

會議助手 App V2 起可以改用「行動知識庫」:由 Claude 定時整理同一個知識庫,不用一直開著這台電腦。做法是把知識庫放上你自己的 GitHub 私人 repo:

⚠️ 直接放在知識庫資料夾(`WIKI`)**裡面**的 PDF、照片、錄音會跟著上傳,**以前刪掉的也會**。不想上傳的話,先不要做下面的步驟

1. 到 GitHub 網頁建一個**空的私人 repo**(**不要**勾 README、.gitignore、授權,不然 repo 一開始就有內容,推不上去)
2. 打開終端機,到知識庫資料夾(例如 `~/LLMWiki/WIKI`;用你自己的位置),依序輸入,**`git push` 成功了才輸入最後一行**(`<帳號>`、`<repo>` 換成你的):

   ```
   cd ~/LLMWiki/WIKI
   git push https://github.com/<帳號>/<repo>.git refs/remotes/origin/master:refs/heads/master
   git remote set-url origin https://github.com/<帳號>/<repo>.git
   ```

   第一次會問 GitHub 帳號與密碼:密碼欄貼 GitHub 的權杖(personal access token),Mac 會記在鑰匙圈。⚠️ 要用這台電腦平常登入的帳號做:背景排程也是用這個帳號推
3. 重跑一次安裝(打開「應用程式」裡的 **wiki-agent**;沿用原本的設定就好)。最後一步會用背景排程的方式試讀、試推 GitHub,不行會說怎麼辦;CLAUDE.md 裡「版本紀錄」那一節會換成接 GitHub 的寫法,一分鐘內程式會自己把它推上 GitHub(電腦要開著)
4. 手機 App 選「有，用我已經有的 repo」,選剛才那個 repo

- 換過去之後,這台電腦照樣可以繼續自動整理(每次推之前會先跟上 GitHub 上的新內容);不想讓電腦整理了,照下面「移除」停掉排程
- 程式原本留在 `wiki-origin.git` 的本機備份不會被刪,也不必刪;`git push` 失敗時什麼都沒變,不用還原,排除問題後再輸入一次就好
- 放在知識庫資料夾**外面**的原件(預設就是旁邊的 `Raw_Sources`)不會上 GitHub,不會跟著過去

### 反過來:手機那邊在整理的庫,改由這台電腦整理

1. 打開終端機,用 `git clone https://github.com/<帳號>/<repo>.git` 把 repo 下載到電腦(例如放成 `~/LLMWiki/WIKI`)。⚠️ 不要用 GitHub 網頁的「Download ZIP」:那樣沒有版本紀錄,接不回 GitHub。第一次會問 GitHub 帳號與密碼:密碼欄貼 GitHub 的權杖(personal access token),Mac 會記在鑰匙圈
2. 安裝 wiki-agent 時,問「你已經有 LLM Wiki 了嗎」回答 y、貼上那個資料夾裡的 CLAUDE.md。分支照 GitHub 的預設分支自己讀,最後一步會試推
3. PDF、照片這些原件不在 GitHub 上,不會跟著 `git clone` 下來。手機有打開「備份原件到 iCloud」(Android 是「備份原件到 Google 雲端硬碟」)的話,安裝時會問「【手機的原件】…要也複製一份到這台電腦的原件資料夾嗎?」,回 **y**,之後自動複製到知識庫旁邊的原件資料夾(只複製,雲端那份不刪)。Android 的原件資料夾是在 App 裡自己選的,Mac 要先裝「Google 雲端硬碟電腦版」。已經裝好的,再跑一次安裝,問「沿用這份(不重填)?」時回 **n** 重填

## 更新

**平常不必自己動手**:程式一天查一次新版,最新版發佈滿 1 天就自己換上——下載新的 wiki-agent,確認是同一位開發者簽章、經過 Apple 公證才換;等正在處理的那一輪做完才換,換完先在背景試讀收件匣與知識庫,讀不到就自己換回原本的版本。舊版改名成「應用程式」裡隱藏的 `.wiki-agent-previous.app` 留著當退路,不必理它。每次自動更新另外寄一封信(有設摘要信的話):

- 「wiki-feeder 已自動更新到 …」:成功,信裡寫這次改了什麼
- 「wiki-feeder 有新版 …:這一版要你動手更新」:這一版有要你自己做的步驟,照下面手動更新
- 「🚨 需要處理｜wiki-feeder 自動更新失敗,已退回 …」:已經退回原本的版本、照常在跑,不急著處理

當日摘要的警示出現「自動更新好幾天沒有查成功」:開機的這幾天都沒能查新版(關機、沒網路的日子不算),可能是自動更新本身出了問題,照下面手動更新一次。

紀錄在 `~/Library/Application Support/wiki-feeder/logs/update.log`。**不想自動更新**:打開終端機,貼上 `open -e ~/Library/Application\ Support/wiki-feeder/config.toml` 按 Enter,在 `[general]` 那段加一行 `auto_update = false`,存檔。

要馬上更新(或信裡請你動手時):照第 5 步的 1～3 再做一次:下載新的 zip、把 wiki-agent 拖進「應用程式」(問要不要取代就按**取代**)、雙擊。終端機會換上新程式,問「沿用這份(不重填)?」時按 Enter。排程會自動換新;新版多要一個權限時會在最後的試讀跳出視窗,按**允許**就好,之前按過的不必重來。

(用終端機那一行裝的:一樣會自動更新;要手動就在 Finder 打開家目錄的 **wiki-agent** 資料夾 → 雙擊 **Update.command**。新版換了 Python 版本時不會自動更新,會寄信請你手動更新:畫面說「Python 換了版本」的話,照它印的新路徑重加完整磁碟取用權限。)

## 移除

- **只停掉自動處理**:Finder 打開家目錄的 **wiki-agent** 資料夾,雙擊 **Remove-Schedule.command**。設定、紀錄、知識庫都不動;要再開,雙擊「應用程式」裡的 wiki-agent
- **整個拿掉**:先做上面那步,再把「應用程式」裡的 wiki-agent、家目錄的 `wiki-agent` 資料夾,和 `~/Library/Application Support/wiki-feeder`(⌘⇧G 貼上這個路徑)丟到垃圾桶。**你的知識庫(`WIKI`、`Raw_Sources`)不在這些地方,不會被刪**。例外:安裝時選了「照樣用同步資料夾」的,知識庫的版本紀錄在 `wiki-feeder` 資料夾的 `wiki-git` 裡,丟掉就沒了,要留的話先搬出來

## 出狀況時

- **信的主旨開頭是「🚨 需要處理」**:打開終端機,打 `cd ~/wiki-agent && claude`,把那封信整封貼給 Claude,請它照 wiki-agent 的規則處理
- **「Claude Code 沒登入或登入過期」**:終端機打 `claude` 重新登入,下一輪就會自己接著做
- **讀不到收件匣**:多半是當初按了「不允許」:左上角  → **系統設定** → **隱私權與安全性** → **檔案與檔案夾** → 找到 **wiki-agent**,把收件匣所在的雲端硬碟(iCloud 雲碟、Google Drive、OneDrive;與「文件」「桌面」)的開關打開,再雙擊一次 wiki-agent 重新檢查(用終端機那一行裝的,是完整磁碟取用權限沒加或被關掉)
- **Android 的會議助手選不到 Google 雲端硬碟**:手機上的「Google 雲端硬碟」App 被停用時,選資料夾的畫面完全不會列出雲端硬碟。到手機的設定 → 應用程式 → 雲端硬碟 → **啟用**,再選一次
- **不想讓 wiki-agent 重啟 iCloud 同步程式**:用「文字編輯」打開 `~/Library/Application Support/wiki-feeder/config.toml`,在 `[inbox]` 那段加一行 `icloud_restart = false`,存檔後雙擊一次 wiki-agent。紀錄在同一個資料夾的 `logs/icloud.log`
- **不要自己在知識庫裡執行 git**(包括請 Claude 幫你 commit):程式只接受它自己驗證過的版本,多一筆就會停下來等人
