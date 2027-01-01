# wiki-agent Mac 安装说明

[English](Mac-Install-Guide.md) | [繁體中文](Mac-Install-Guide.zh-TW.md) | **简体中文**

照顺序做,大约 30～40 分钟(大多是等下载)。每一步都写了「在哪里、按什么、会看到什么」;画面跟这里写的不一样,就停下来把画面拍给帮你装的人看。

## 0. 先准备收件的云端硬盘

手机发送的文件会先到云端硬盘里的收件文件夹 `_WikiBox`。用哪一个看你的手机(两种都用就两个都做):

- **iPhone → iCloud 云盘**:左上角  → **系统设置** → 最上面点**你的名字** → **iCloud** → **iCloud 云盘**,开关要是开的(和 iPhone 登录同一个 Apple 账号);打开 **Finder**,左边栏看得到 **iCloud 云盘** 就对了
- **Android → Google 云端硬盘**:到 <https://www.google.com/drive/download/> 下载安装「Google 云端硬盘电脑版」,登录和手机同一个 Google 账号(macOS 问要不要允许系统延伸功能时按允许);Finder 左边栏出现 **Google Drive** 就对了。之后在 Finder 对「我的云端硬盘」里的 `_WikiBox` 按右键 → **可离线使用**(安装程序建好文件夹之后再做)

会议助手电脑版也可以把文件送进来:Mac 上首选 iCloud 云盘,OneDrive、Google 云端硬盘也可以。

## 1. 打开「终端」

之后好几步都要用到它:按 **⌘ + 空白键**(Spotlight),打 `终端`,按 Enter。会出现一个白底(或黑底)的文字窗口,这就是终端。**粘贴指令用 ⌘V,按 Enter 运行。**

## 2. 装 Claude Code 并登录

1. 在终端粘贴这一行,按 Enter:
   ```bash
   curl -fsSL https://claude.ai/install.sh | bash
   ```
   跑完会说安装好了(画面要你把某个文件夹加进 PATH 的话,照它印的那一行粘贴运行)
2. 再打 `claude` 按 Enter。第一次会问主题颜色(按 Enter 就好),接着选登录方式——选 **Claude 账号(订阅)** 那一项,浏览器会自动打开 Claude 的登录页,登录你自己的账号、按**授权**
3. 回到终端,看到可以打字的提示就是登录好了。打 `/exit` 按 Enter 离开

## 3. (选做)Scribe2MD(把录音、文档转成文字)

不装也能用:PDF、照片、Word／Excel／PowerPoint、EPUB 这些摄入时由 Claude 直接读(较花 token;Office 文档里的图读不到)。**录音、视频要有 Scribe2MD 才会处理**(旧版 .doc／.xls／.ppt、Outlook 的 .msg 也要):没装时这些文件留在待处理文件夹、摘要信每天提醒一次,之后要装再跑一次安装程序、问「沿用这份(不重填)?」时回 n 重填,下一轮自动处理。

**这一步不用先做什么**:第 5 步安装程序会问「【转写】要下载安装 Scribe2MD 吗?」,回 **y** 就从 wiki-agent 自己的发布页下载(约 1 GB,会显示进度,接着自动装好,第一次要几分钟)。已经在用会议助手电脑版(Notetaker Desktop,旧名 scribe2md)的,会自动找到它的转文件引擎来用。

## 4. (可以先跳过)准备 Gmail 的应用专用密码

摘要信要用 Gmail 寄。不想收信可以跳过,之后再双击一次 wiki-agent 就能补设。

1. 浏览器打开 <https://myaccount.google.com/security>,确认**两步骤验证**是开的
2. 打开 <https://myaccount.google.com/apppasswords>,名称打 `wiki-agent`,按**创建**
3. 画面会出现一组 16 个字母的密码——**先留着这个画面**,第 5 步会用到(只会显示这一次)

## 5. 安装 wiki-agent

1. 浏览器打开 <https://github.com/VincentLiang1/wiki-agent/releases/latest/download/wiki-agent-mac.zip>,会下载 **wiki-agent-mac.zip**
2. 打开「下载项目」文件夹,双击 zip 解压缩,把解出来的 **wiki-agent** **拖进「应用程序」文件夹**。⚠️ 一定要先拖进去:直接在「下载项目」里双击,它会请你先搬过去
3. 打开「应用程序」,**双击 wiki-agent**。第一次会问「“wiki-agent”是从互联网下载的 App,确定要打开吗?」,按**打开**
4. 会自动打开一个终端窗口,接着照下面做

**一打开先选语言**(在装任何东西之前;之后的画面、问题、摘要信、警示、新建的知识库都只用这个语言,问答不会再问一次):

```
語言 / 语言 / Language:1 繁體中文  2 简体中文  3 English(Enter = 简体中文)
```

直接按 Enter 用电脑界面的语言(重跑安装时是上次选的);要换就输入编号(简体中文 2、English 3)。

(备用方式:在终端粘贴 `curl -fsSL https://raw.githubusercontent.com/VincentLiang1/wiki-agent/main/install.sh | bash` 也能装,问答一样;但这样装的要另外把一个可执行文件加进「完全磁盘访问权限」,终端画面会教你怎么做。)

### 5-1. 命令行开发工具(第一次才会有)

会跳出一个窗口:「"git" 指令需要命令行开发者工具。你要现在安装工具吗?」

- 按 **安装**(不要按「取得 Xcode」)→ 授权合约按 **同意** → 等进度条跑完(约 5～15 分钟)→ 按 **完成**
- 终端会自己接着做,不用再贴一次

接着它会自己装 uv、把程序放到家目录的 `wiki-agent` 文件夹、准备 Python 环境(第一次要几分钟)。

### 5-2. 回答问题

每一题后面都有「(直接按 Enter = …)」,**大多直接按 Enter 就好**:

| 题目 | 怎么答 |
| --- | --- |
| 检查 Claude Code | 自动。看到 `✓ …(已登录)` 才会继续;说没登录就回第 2 步 |
| 【知识库】你已经有 LLM Wiki 了吗? | 已经有(文件夹里有 `CLAUDE.md`):Enter 或 `y`。还没有:`n` |
| 【CLAUDE.md】 | (已经有才会问)程序找到的话直接 Enter;不然把知识库文件夹(或它的 `CLAUDE.md`)从 Finder **拖进终端窗口**再按 Enter。程序照 `CLAUDE.md` 找出原件文件夹与新文件入口(看不出来才请 Claude 读一次,十几秒),列出来让你确认,对就 Enter(新文件入口用你 `CLAUDE.md` 写的文件夹,名字不限)。你改的原件文件夹或入口跟 `CLAUDE.md` 写的不同时会再问一次,默认用 `CLAUDE.md` 的 |
| 【知识库】WIKI 文件夹 | (还没有才会问)直接 Enter,问要不要创建再 Enter。`WIKI` 是知识库本体,放规则文件 `CLAUDE.md` 与 AI 整理好的笔记;旁边并排的 `Raw_Sources` 放原始数据。文件夹长什么样子见〈[什么是 LLM Wiki](What-is-LLM-Wiki.zh-CN.md)〉的「知识库长什么样子?」 |
| 【原件文件夹】 | (还没有才会问)Enter(WIKI 旁边的 `Raw_Sources`) |
| ⚠ ……在 iCloud 云盘(或 OneDrive、Dropbox……)里 | 知识库或原件文件夹放在同步文件夹里才会出现。**不要放在 OneDrive、iCloud 云盘、Dropbox、Google Drive 这类同步文件夹**(含被同步的「文稿」「桌面」):文件可能只留在云端、别台设备同时改会冒出冲突副本,知识库的版本记录被同步也会坏。直接 Enter 换一个位置(建议家目录的 `LLMWiki`);已经有的知识库要自己搬过去再重跑安装。坚持要放:打 `2`,看完后果打 `yes`,版本记录(git)改放在这台电脑的 wiki-feeder 文件夹、不放在同步文件夹——冲突副本、只在云端的文件不会因此消失 |
| 【收件箱】会议助手发送的文件放在云端硬盘的收件文件夹…… | 先看它印的说明。「要收 iCloud 云盘的文件吗?」用 iPhone 就 Enter(找得到 iCloud 云盘时默认要收);「要收 OneDrive／Google 云端硬盘的文件吗?」默认不收,用 Android 的在 Google 云端硬盘那题打 **y**。每个要收的,文件夹 Enter(各自的 `_WikiBox`)、问「还没有,要创建吗?」再 Enter。可以选好几个,至少一个;没选的不会去看 |
| 【声纹同步文件夹】有做安装说明第 7 节(手机与电脑共用声纹与名词对照表)吗? | 没做第 7 节就 Enter(默认 n)。做了就 **y**,再 Enter 接受建议的 `_ScribeSync`(跟 `_WikiBox` 同一层),或粘贴你建的文件夹;选到 `_WikiBox`、原件文件夹、知识库里面的会被挡下来重问 |
| (不用回答)「✓ 已建好 CLAUDE.md、Wiki_Pages/index.md」 | (新的知识库才会出现)安装程序直接写好固定的规则文件 `CLAUDE.md` 与目录 `index.md`,用你选的语言,不花 Claude 额度。想改规则,之后直接编辑 `CLAUDE.md` |
| 要在 CLAUDE.md 最后补上「版本记录由 wiki-feeder 代管」吗? | (原本就有 `CLAUDE.md` 才会问)Enter(要)。原本的规则不会被改,只在最后加一节 |
| 【知识库名称】 | 摘要信上显示的名字,Enter 或打一个你喜欢的 |
| 【转写】 | 已经有 Scribe2MD 会显示「找到 Scribe2MD …」直接过。没有会问「要下载安装 Scribe2MD 吗?」:回 **y** 下载(约 1 GB,会显示进度);**直接 Enter(默认 n)跳过** |
| 【摘要信】寄件的 Gmail | 默认是你 Claude 登录的 Gmail;要用别的就打上去;不寄信就输入 `-` |
| Gmail 的应用专用密码 | 粘贴第 4 步那 16 个字(**打字时画面不会显示**,粘贴后直接按 Enter)。接着会寄一封测试信,手机收到就对了 |
| 读得到收件箱吗 | 自动。选了的每一个都看到 `可读`(例如 `iCloud	可读`、`Google Drive	可读`)就对了 |
| 装定时任务 | 自动。看到三行 `…:已装好`(第三行是每 3 分钟的简易看门狗:某一轮卡住、定时任务没在跑时写进摘要信;也负责重启卡住的 iCloud) |

### 5-3. 允许读取(一定要做)

定时任务在背景跑,macOS 要你允许它读收件箱所在的云端硬盘。终端说「准备好了按 Enter」时按 Enter:

1. 画面会跳出「“wiki-agent”想要访问 iCloud 云盘中的文件」的窗口,按**允许**。这个允许也让 wiki-agent 读得到 iCloud 的同步状态:它每 15 分钟重启一次这台 Mac 的 iCloud 同步程序(每次停几秒)——Mac 的 iCloud 偶尔会卡住,手机传上去了、这台却一直没下载,重启才会好
2. 选了 Google 云端硬盘或 OneDrive 的,会再跳一次「想要取用 Google Drive(或 OneDrive)中的文件」;知识库放在「文档」或「桌面」底下的话也会再跳一次,一样按**允许**
3. 看到 `✓ launchd 底下读得到收件箱` 就完成了;说读不到的话,照「出状况时」的「读不到收件箱」打开开关,再试一次

最后看到 `✓ 安装完成` 就可以关掉终端。

## 6. 确认真的在动

1. 在 iPhone 打开 **文件** App → **iCloud 云盘** → **_WikiBox**,随便丢一个文件进去(例如用「语音备忘录」分享一段录音、或拍一张白板照存到这里)。用 Android 的:会议助手 App → **设置** → **发送文件夹**选 Google 云端硬盘里的 `_WikiBox`,再发送一场会议
2. 等几分钟(录音越长越久)。在 Mac 的 Finder 打开家目录的 `LLMWiki/WIKI/Wiki_Pages`(或你选的知识库),会多出一页;原文件被归到 `Raw_Sources` 底下的主题文件夹
3. 有设摘要信的话,会收到一封「wiki-feeder 摄入摘要」

没动静的话看记录:Finder 按 **⌘ + Shift + G**,粘贴 `~/Library/Application Support/wiki-feeder/logs`,打开 `feeder.log` 看最后几行。

## 7. (选做)手机与电脑共用声纹与名词对照表

在 iPhone App「会议助手」、Mac 的会议助手电脑版命名过的人,另一台也认得。这是这两个 App 的功能(会议助手电脑版到 <https://github.com/VincentLiang1/notetaker-desktop/releases/latest> 下载;第 3 节的 Scribe2MD 没有这个功能),wiki-agent 不用设置;每一台都选**同一个 iCloud 云盘里的文件夹**就好。

手机 App「会议助手」下载:[iPhone(App Store)](https://apps.apple.com/tw/app/id6824144336)、[Android(Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md)。

用 Android 的:下面的 **iCloud 云盘** 一律换成 **Google 云端硬盘**(「我的云端硬盘」最上层),手机选 Google 云端硬盘里的 `_ScribeSync`。

1. Finder 打开 **iCloud 云盘**,在最上层添加文件夹 `_ScribeSync`(右键 → **添加文件夹**)。⚠️ **不可以放在 `_WikiBox` 里面**(那里的文件会被送进知识库,声纹与真名就跟着进去)
2. 对 `_ScribeSync` 按右键 → **永远保留在此设备上**(没有这一项就跳过)
3. Mac 打开「应用程序」里的「**会议助手电脑版**」(Notetaker Desktop)→ **声音→MD** → **名单与声纹**,中间「声纹数据管理」那栏最底下的「声纹同步文件夹」按**选择文件夹…**,选刚刚的 `_ScribeSync`。画面与选文件夹窗口写的是「OneDrive 里的文件夹」,选 iCloud 云盘里的也可以;选到 `_WikiBox` 里面(或包着它)的文件夹会被挡下来
4. 手机打开「会议助手」App → **设置** →「声纹与名单」的**声纹同步文件夹** → **iCloud 云盘** → `_ScribeSync`。设置里没有这一项,是 App 还在「只要逐字稿」模式:到**设置 › 模式切换**选「收进 LLM Wiki」,再选「电脑知识库」
5. 告诉 wiki-agent 这个文件夹在哪:安装程序会问「【声纹同步文件夹】有做安装说明第 7 节(手机与电脑共用声纹与名词对照表)吗?」,回 **y**,再接受建议的或粘贴你建的文件夹。已经装好的,照当初安装的方式再跑一次安装程序,问「沿用这份(不重填)?」时回 **n** 重填。设置里还没有这个文件夹之前,不会产生名词对照表

设好之后,Mac 那栏底下的「上次同步」、手机的「立即同步」底下会列出另一台最后一次改动的时间。

设好之后,手机生成会议草稿时也会用到**名词对照表**:把语音识别听错的人名、公司、术语换成正确写法。对照表不用另外维护,是你平常指正 Claude 时一点一点累积的,wiki-agent 每一轮摄入完自动放进 `_ScribeSync`,手机同步时一起带过去(手机的**设置 › 离线 AI 会议草稿识别 › 名词对照表**看得到)。`_ScribeSync` 要照第 1 步建在 iCloud 云盘最上层(名字可以自己取,每台用同一个),而且要照第 5 步告诉安装程序,wiki-agent 才会把对照表放进去。

**看到写错怎么办**:不用自己改文件。在会议页看到人名、公司、术语写错,打开 Claude 桌面版(打开知识库文件夹)直接跟它说,例如:

- 「10/21 业务周会那页的『王小明』应该是『王筱明』」
- 「昨天那场会议一直出现的『艾克米』是客户 Acme」
- 「『林大』是林达,只有业务周会会听错成这样」
- 「『张经理』那条换错了,拿掉」

Claude 会改正页面,同时把这条记进知识库的名词校正表(`memory/name-corrections.md`),之后的会议草稿与摄入就照正确写法。两个字的中文词(例如「林大」)要讲是哪个会议系列才会换,免得「基金」「政策」这类常用词每场都被改掉。(安装时有答应在 CLAUDE.md 补上「名词校正表」那一节,Claude 才知道要记;当时没补的话重跑一次安装)

⚠️ wiki-agent 自动转写录音时不会套用声纹,逐字稿里是「讲者1」「讲者2」。要名字的话,先在手机 App 或会议助手电脑版里转好、命名,再把逐字稿送进 `_WikiBox`。

## (选做)改成手机也能整理:把知识库放上 GitHub

会议助手 App V2 起可以改用「移动知识库」:由 Claude 定时整理同一个知识库,不用一直开着这台电脑。做法是把知识库放上你自己的 GitHub 私人 repo:

⚠️ 直接放在知识库文件夹(`WIKI`)**里面**的 PDF、照片、录音会跟着上传,**以前删掉的也会**。不想上传的话,先不要做下面的步骤

1. 到 GitHub 网页建一个**空的私人 repo**(**不要**勾 README、.gitignore、授权,不然 repo 一开始就有内容,推不上去)
2. 打开终端,到知识库文件夹(例如 `~/LLMWiki/WIKI`;用你自己的位置),依序输入,**`git push` 成功了才输入最后一行**(`<账号>`、`<repo>` 换成你的):

   ```
   cd ~/LLMWiki/WIKI
   git push https://github.com/<账号>/<repo>.git refs/remotes/origin/master:refs/heads/master
   git remote set-url origin https://github.com/<账号>/<repo>.git
   ```

   第一次会问 GitHub 账号与密码:密码栏贴 GitHub 的令牌(personal access token),Mac 会记在钥匙串。⚠️ 要用这台电脑平常登录的账号做:背景定时任务也是用这个账号推
3. 重跑一次安装(打开「应用程序」里的 **wiki-agent**;沿用原本的设置就好)。最后一步会用背景定时任务的方式试读、试推 GitHub,不行会说怎么办;CLAUDE.md 里「版本记录」那一节会换成接 GitHub 的写法,一分钟内程序会自己把它推上 GitHub(电脑要开着)
4. 手机 App 选「有，用我已经有的 repo」,选刚才那个 repo

- 换过去之后,这台电脑照样可以继续自动整理(每次推之前会先跟上 GitHub 上的新内容);不想让电脑整理了,照下面「移除」停掉定时任务
- 程序原本留在 `wiki-origin.git` 的本机备份不会被删,也不必删;`git push` 失败时什么都没变,不用还原,排除问题后再输入一次就好
- 放在知识库文件夹**外面**的原件(默认就是旁边的 `Raw_Sources`)不会上 GitHub,不会跟着过去

### 反过来:手机那边在整理的库,改由这台电脑整理

1. 打开终端,用 `git clone https://github.com/<账号>/<repo>.git` 把 repo 下载到电脑(例如放成 `~/LLMWiki/WIKI`)。⚠️ 不要用 GitHub 网页的「Download ZIP」:那样没有版本记录,接不回 GitHub。第一次会问 GitHub 账号与密码:密码栏贴 GitHub 的令牌(personal access token),Mac 会记在钥匙串
2. 安装 wiki-agent 时,问「你已经有 LLM Wiki 了吗」回答 y、粘贴那个文件夹里的 CLAUDE.md。分支照 GitHub 的默认分支自己读,最后一步会试推
3. PDF、照片这些原件不在 GitHub 上,不会跟着 `git clone` 下来。手机有打开「备份原件到 iCloud」(Android 是「备份原件到 Google 云端硬盘」)的话,安装时会问「【手机的原件】…要也拷贝一份到这台电脑的原件文件夹吗?」,回 **y**,之后自动拷贝到知识库旁边的原件文件夹(只拷贝,云端那份不删)。Android 的原件文件夹是在 App 里自己选的,Mac 要先装「Google 云端硬盘电脑版」。已经装好的,再跑一次安装,问「沿用这份(不重填)?」时回 **n** 重填

## 更新

**平常不必自己动手**:程序一天查一次新版,最新版发布满 1 天就自己换上——下载新的 wiki-agent,确认是同一位开发者签名、经过 Apple 公证才换;等正在处理的那一轮做完才换,换完先在后台试读收件箱与知识库,读不到就自己换回原本的版本。旧版改名成「应用程序」里隐藏的 `.wiki-agent-previous.app` 留着当退路,不必理它。每次自动更新另外寄一封信(有设摘要信的话):

- 「wiki-feeder 已自动更新到 …」:成功,信里写这次改了什么
- 「wiki-feeder 有新版 …:这一版要你动手更新」:这一版有要你自己做的步骤,照下面手动更新
- 「🚨 需要处理｜wiki-feeder 自动更新失败,已退回 …」:已经退回原本的版本、照常在跑,不急着处理

当日摘要的警示出现「自动更新好几天没有查成功」:开机的这几天都没能查新版(关机、没网络的日子不算),可能是自动更新本身出了问题,照下面手动更新一次。

记录在 `~/Library/Application Support/wiki-feeder/logs/update.log`。**不想自动更新**:打开终端,粘贴 `open -e ~/Library/Application\ Support/wiki-feeder/config.toml` 按 Enter,在 `[general]` 那段加一行 `auto_update = false`,保存。

要马上更新(或信里请你动手时):照第 5 步的 1～3 再做一次:下载新的 zip、把 wiki-agent 拖进「应用程序」(问要不要取代就按**取代**)、双击。终端会换上新程序,问「沿用这份(不重填)?」时按 Enter。定时任务会自动换新;新版多要一个权限时会在最后的试读跳出窗口,按**允许**就好,之前按过的不必重来。

(用终端那一行装的:一样会自动更新;要手动就在 Finder 打开家目录的 **wiki-agent** 文件夹 → 双击 **Update.command**。新版换了 Python 版本时不会自动更新,会寄信请你手动更新:画面说「Python 换了版本」的话,照它印的新路径重加完全磁盘访问权限。)

## 移除

- **只停掉自动处理**:Finder 打开家目录的 **wiki-agent** 文件夹,双击 **Remove-Schedule.command**。设置、记录、知识库都不动;要再开,双击「应用程序」里的 wiki-agent
- **整个拿掉**:先做上面那步,再把「应用程序」里的 wiki-agent、家目录的 `wiki-agent` 文件夹,和 `~/Library/Application Support/wiki-feeder`(⌘⇧G 粘贴这个路径)丢到垃圾桶。**你的知识库(`WIKI`、`Raw_Sources`)不在这些地方,不会被删**。例外:安装时选了「照样用同步文件夹」的,知识库的版本记录在 `wiki-feeder` 文件夹的 `wiki-git` 里,丢掉就没了,要留的话先搬出来

## 出状况时

- **信的主旨开头是「🚨 需要处理」**:打开终端,打 `cd ~/wiki-agent && claude`,把那封信整封贴给 Claude,请它照 wiki-agent 的规则处理
- **「Claude Code 没登录或登录过期」**:终端打 `claude` 重新登录,下一轮就会自己接着做
- **读不到收件箱**:多半是当初按了「不允许」:左上角  → **系统设置** → **隐私与安全性** → **文件和文件夹** → 找到 **wiki-agent**,把收件箱所在的云端硬盘(iCloud 云盘、Google Drive、OneDrive;与「文稿」「桌面」)的开关打开,再双击一次 wiki-agent 重新检查(用终端那一行装的,是完全磁盘访问权限没加或被关掉)
- **Android 的会议助手选不到 Google 云端硬盘**:手机上的「Google 云端硬盘」App 被禁用时,选文件夹的画面完全不会列出云端硬盘。到手机的设置 → 应用程序 → 云端硬盘 → **激活**,再选一次
- **不想让 wiki-agent 重启 iCloud 同步程序**:用「文本编辑」打开 `~/Library/Application Support/wiki-feeder/config.toml`,在 `[inbox]` 那段加一行 `icloud_restart = false`,保存后双击一次 wiki-agent。记录在同一个文件夹的 `logs/icloud.log`
- **不要自己在知识库里运行 git**(包括请 Claude 帮你 commit):程序只接受它自己验证过的版本,多一笔就会停下来等人
