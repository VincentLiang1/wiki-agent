# wiki-agent Windows 安装说明

[English](Windows-Install-Guide.md) | [繁體中文](Windows-Install-Guide.zh-TW.md) | **简体中文**

照顺序做,大约 30～40 分钟(大多是等下载)。画面跟这里写的不一样,就停下来把画面拍给帮你装的人看。

## 1. 装收件的云端硬盘

手机发送的文件会先到云端硬盘里的收件文件夹 `_WikiBox`。用哪一个看你的手机(两种都用就两个都装):

- **iPhone → iCloud for Windows**:开始功能表打开 **Microsoft Store**,搜索 **iCloud**,安装;打开 iCloud,登录和 iPhone 同一个 Apple 账号,勾选 **iCloud 云盘**,按**套用**;文件总管左边栏看得到 **iCloud 云盘**(`C:\Users\<你的名字>\iCloudDrive`)就对了
- **Android → Google 云端硬盘电脑版**:到 <https://www.google.com/drive/download/> 下载安装,登录和手机同一个 Google 账号;文件总管出现 **Google Drive** 磁盘(通常是 `G:`,里面有「我的云端硬盘」)就对了

会议助手电脑版也可以把文件送进来:Windows 上首选 OneDrive(Windows 内置),iCloud 云盘、Google 云端硬盘也可以。

## 2. 装 Claude Code 并登录

1. 开始功能表打 `PowerShell`,打开 **Windows PowerShell**
2. 粘贴这一行(右键就是粘贴),按 Enter:
   ```powershell
   irm https://claude.ai/install.ps1 | iex
   ```
3. 跑完后**关掉这个窗口、重开一个新的 PowerShell**,打 `claude` 按 Enter。选登录方式时选 **Claude 账号(订阅)**,浏览器会打开 Claude 的登录页,登录你自己的账号、按**授权**
4. 回到 PowerShell,看到可以打字的提示就是登录好了。打 `/exit` 按 Enter 离开

## 3. (选做)Scribe2MD(把录音、文档转成文字)

不装也能用:PDF、照片、Word／Excel／PowerPoint、EPUB 这些摄入时由 Claude 直接读(较花 token;Office 文档里的图读不到)。**录音、视频要有 Scribe2MD 才会处理**(旧版 .doc／.xls／.ppt、Outlook 的 .msg 也要):没装时这些文件留在待处理文件夹、摘要信每天提醒一次,之后要装再跑一次安装程序、问「沿用这份(不重填)?」时回 n 重填,下一轮自动处理。

**这一步不用先做什么**:第 5 步安装程序会问「【转写】要下载安装 Scribe2MD 吗?」,回 **y** 就从 wiki-agent 自己的发布页下载(约 1 GB,会显示进度,接着自动装好,第一次要几分钟)。已经在用会议助手电脑版(Notetaker Desktop,旧名 scribe2md)的,会自动找到它的转文件引擎来用。

## 4. (可以先跳过)准备 Gmail 的应用专用密码

摘要信要用 Gmail 寄。不想收信可以跳过,之后再跑一次 `Install.bat` 设置。

1. 浏览器打开 <https://myaccount.google.com/security>,确认**两步骤验证**是开的
2. 打开 <https://myaccount.google.com/apppasswords>,名称打 `wiki-agent`,按**创建**
3. 画面会出现一组 16 个字母的密码——**先留着这个画面**,第 5 步会用到

## 5. 安装 wiki-agent

1. 浏览器打开 <https://github.com/VincentLiang1/wiki-agent/releases/latest/download/wiki-agent-win.zip>,下载 **wiki-agent-win.zip**(**不需要 GitHub 账号**)。浏览器说这类文件可能有害的话,选**保留**
2. 在「下载」文件夹对 zip 按右键 →「**全部解压缩**」,目的地改成 `C:\`,解出来就是 `C:\wiki-agent`。⚠️ 不要解到桌面或「文档」:这两个地方常被 OneDrive 同步。开了 OneDrive 的文件夹备份之后,文件总管里的「文档」「桌面」实际位置是 `C:\Users\<账号>\OneDrive\文档`、`OneDrive\Desktop` 这类(文件夹名依 Windows 的语言而不同);`C:\Users\<账号>\Documents` 这时是另一个本机文件夹,看起来一样、其实不同。要确认某个文件夹在哪里,打开它、点文件总管上方的网址列,看完整路径里有没有 `OneDrive`
3. 打开 `C:\wiki-agent`,双击 **Install.bat**。跳出蓝色的安全性警告(「Windows 已保护您的电脑」之类)的话,按**其他信息** → **仍要运行**

**一打开先选语言**(在装任何东西之前;之后的画面、问题、摘要信、警示、新建的知识库都只用这个语言,问答不会再问一次):

```
語言 / 语言 / Language:1 繁體中文  2 简体中文  3 English(Enter = 简体中文)
```

直接按 Enter 用电脑界面的语言(重跑安装时是上次选的);要换就输入编号(简体中文 2、English 3)。

4. 接着列出「开始之前请先做好这三件事」(就是上面第 1～3 步),按任意键继续
5. 没有 Git、uv 的话它会自己装(可能跳出「是否允许变更」,按**是**;程序要用 Git 帮你的知识库留版本记录),接着装好需要的套件
6. 「打开 Windows 长路径支持」时会跳出**用户帐户控制**,按**是**(只有这一步需要系统管理员;已经开过就不会问)

### 5-1. 回答问题

每一题后面都有「(直接按 Enter = …)」,**大多直接按 Enter 就好**:

| 题目 | 怎么答 |
| --- | --- |
| 检查 Claude Code | 自动。看到 `✓ …(已登录)` 才会继续;说没登录就回第 2 步 |
| 【知识库】你已经有 LLM Wiki 了吗? | 已经有(文件夹里有 `CLAUDE.md`):Enter 或 `y`。还没有:`n` |
| 【CLAUDE.md】 | (已经有才会问)程序找到的话直接 Enter;不然在文件总管的网址列拷贝知识库文件夹的路径、粘贴再按 Enter。程序照 `CLAUDE.md` 找出原件文件夹与新文件入口(看不出来才请 Claude 读一次,十几秒),列出来让你确认,对就 Enter(新文件入口用你 `CLAUDE.md` 写的文件夹,名字不限)。你改的原件文件夹或入口跟 `CLAUDE.md` 写的不同时会再问一次,默认用 `CLAUDE.md` 的 |
| 【知识库】WIKI 文件夹 | (还没有才会问)直接 Enter,问要不要创建再 Enter。`WIKI` 是知识库本体,放规则文件 `CLAUDE.md` 与 AI 整理好的笔记;旁边并排的 `Raw_Sources` 放原始数据。文件夹长什么样子见〈[什么是 LLM Wiki](What-is-LLM-Wiki.zh-CN.md)〉的「知识库长什么样子?」 |
| 【原件文件夹】 | (还没有才会问)Enter(WIKI 旁边的 `Raw_Sources`);新的知识库会问「还没有,要创建吗?」再 Enter |
| ⚠ ……在 iCloud 云盘(或 OneDrive、Dropbox……)里 | 知识库或原件文件夹放在同步文件夹里才会出现。**不要放在 OneDrive、iCloud 云盘、Dropbox、Google Drive 这类同步文件夹**(含被同步的「文档」「桌面」;开了 OneDrive 备份时它们的实际位置在 `C:\Users\<账号>\OneDrive\` 底下,跟 `C:\Users\<账号>\Documents` 是两个不同的文件夹。知识库在哪里,在知识库文件夹里点文件总管的网址列,看完整路径有没有 `OneDrive`):文件可能只留在云端、别台设备同时改会冒出冲突副本,知识库的版本记录被同步也会坏。直接 Enter 换一个位置(建议家目录的 `LLMWiki`);已经有的知识库要自己搬过去再重跑安装。坚持要放:打 `2`,看完后果打 `yes`,版本记录(git)改放在这台电脑的 wiki-feeder 文件夹、不放在同步文件夹——冲突副本、只在云端的文件不会因此消失 |
| 【收件箱】会议助手发送的文件放在云端硬盘的收件文件夹…… | 先看它印的说明。第一题「要收 OneDrive 的文件吗?」是给会议助手电脑版用的(找得到 OneDrive 时默认要收):只用手机的打 **n**。用 iPhone 的在「要收 iCloud 云盘的文件吗?」打 **y**,用 Android 的在 Google 云端硬盘那题打 **y**。每个要收的,文件夹 Enter(各自的 `_WikiBox`)、问「还没有,要创建吗?」再 Enter。可以选好几个,至少一个;没选的不会去看 |
| 【声纹同步文件夹】有做安装说明第 7 节(手机与电脑共用声纹与名词对照表)吗? | 没做第 7 节就 Enter(默认 n)。做了就 **y**,再 Enter 接受建议的 `_ScribeSync`(跟 `_WikiBox` 同一层),或粘贴你建的文件夹;选到 `_WikiBox`、原件文件夹、知识库里面的会被挡下来重问 |
| (不用回答)「✓ 已建好 CLAUDE.md、Wiki_Pages/index.md」 | (新的知识库才会出现)安装程序直接写好固定的规则文件 `CLAUDE.md` 与目录 `index.md`,用你选的语言,不花 Claude 额度。想改规则,之后直接编辑 `CLAUDE.md` |
| 要在 CLAUDE.md 最后补上「版本记录由 wiki-feeder 代管」吗? | (原本就有 `CLAUDE.md` 才会问)Enter(要)。原本的规则不会被改,只在最后加一节 |
| 【知识库名称】 | Enter 或打一个你喜欢的 |
| 【转写】 | 已经有 Scribe2MD 会显示「找到 Scribe2MD …」直接过(以前自己解压的旧版 scribe2md 则会列出来,Enter 选第 1 个、试转一个小文件)。没有会问「要下载安装 Scribe2MD 吗?」:回 **y** 下载(约 1 GB,会显示进度);**直接 Enter(默认 n)跳过** |
| 【摘要信】寄件的 Gmail | 默认是你 Claude 登录的 Gmail;不寄信就输入 `-` |
| 收件信箱 | Enter(寄给自己) |
| 要(重新)输入 Gmail 应用专用密码吗? | Enter |
| Gmail 的应用专用密码 | 粘贴第 4 步那 16 个字(打字时不会显示),按 Enter。会寄一封测试信 |
| 读得到收件箱吗 | 自动。选了的每一个都看到 `可读`(例如 `iCloud	可读`、`Google Drive	可读`)就对了 |
| 装定时任务 | 自动 |

之后重跑 `Install.bat`(例如要补设摘要信)会先列出现在的设置、问「沿用这份(不重填)?」:要改就输入 `n`。

看到 `✓ 安装完成` 就可以关掉窗口。之后每分钟会在背景跑一次,**不会跳出任何窗口**。

## 6. 确认真的在动

1. 在 iPhone 打开 **文件** App → **iCloud 云盘** → **_WikiBox**,丢一个文件进去。用 Android 的:会议助手 App → **设置** → **发送文件夹**选 Google 云端硬盘里的 `_WikiBox`,再发送一场会议
2. 等几分钟。在文件总管上方的网址列粘贴 `%USERPROFILE%\LLMWiki\WIKI\Wiki_Pages` 按 Enter(或你选的知识库的完整路径;不要从左边栏的「文档」去找,那里可能是 OneDrive 里的另一个文件夹),会多出一页;原文件被归到 `Raw_Sources` 底下的主题文件夹
3. 有设摘要信的话,会收到一封「wiki-feeder 摄入摘要」

没动静的话看记录:文件总管网址列粘贴 `%LOCALAPPDATA%\wiki-feeder\logs`,打开 `feeder.log` 看最后几行。

## 7. (选做)手机与电脑共用声纹与名词对照表

在 iPhone App「会议助手」、电脑的会议助手电脑版命名过的人,另一台也认得。这是这两个 App 的功能(会议助手电脑版到 <https://github.com/VincentLiang1/notetaker-desktop/releases/latest> 下载;第 3 节的 Scribe2MD 没有这个功能),wiki-agent 不用设置;每一台都选**同一个 iCloud 云盘里的文件夹**就好。

手机 App「会议助手」下载:[iPhone(App Store)](https://apps.apple.com/tw/app/id6824144336)、[Android(Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md)。

用 Android 的:下面的 **iCloud 云盘** 一律换成 **Google 云端硬盘**(「我的云端硬盘」最上层),手机选 Google 云端硬盘里的 `_ScribeSync`。

1. 文件总管打开 **iCloud 云盘**,在最上层添加文件夹 `_ScribeSync`。⚠️ **不可以放在 `_WikiBox` 里面**(那里的文件会被送进知识库,声纹与真名就跟着进去)
2. 对 `_ScribeSync` 按右键 → **永远保留在此设备上**(没有这一项就跳过)
3. 电脑打开桌面上的「**会议助手电脑版**」(Notetaker Desktop)→ **声音→MD** → **名单与声纹**,中间「声纹数据管理」那栏最底下的「声纹同步文件夹」按**选择文件夹…**,选刚刚的 `_ScribeSync`。画面与选文件夹窗口写的是「OneDrive 里的文件夹」,选 iCloud 云盘里的也可以;选到 `_WikiBox` 里面(或包着它)的文件夹会被挡下来
4. 手机打开「会议助手」App → **设置** →「声纹与名单」的**声纹同步文件夹** → **iCloud 云盘** → `_ScribeSync`。设置里没有这一项,是 App 还在「只要逐字稿」模式:到**设置 › 模式切换**选「收进 LLM Wiki」,再选「电脑知识库」
5. 告诉 wiki-agent 这个文件夹在哪:安装程序会问「【声纹同步文件夹】有做安装说明第 7 节(手机与电脑共用声纹与名词对照表)吗?」,回 **y**,再接受建议的或粘贴你建的文件夹。已经装好的,再跑一次 Install.bat,问「沿用这份(不重填)?」时回 **n** 重填。设置里还没有这个文件夹之前,不会产生名词对照表

设好之后,电脑那栏底下的「上次同步」、手机的「立即同步」底下会列出另一台最后一次改动的时间。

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
2. 打开命令窗口(开始功能表搜索「命令提示字符」),到知识库文件夹(例如 `C:\Users\<账号>\LLMWiki\WIKI`;用你自己的位置),依序输入,**`git push` 成功了才输入最后一行**(`<账号>`、`<repo>` 换成你的):

   ```
   cd "C:\Users\<账号>\LLMWiki\WIKI"
   git push https://github.com/<账号>/<repo>.git refs/remotes/origin/master:refs/heads/master
   git remote set-url origin https://github.com/<账号>/<repo>.git
   ```

   第一次会跳出 GitHub 的登录窗口,登录后 Windows 会记在凭据管理器。⚠️ 要用这台电脑平常登录的账号做:背景定时任务也是用这个账号推
3. 重跑一次安装(双击 `C:\wiki-agent` 里的 **Install.bat**;沿用原本的设置就好)。最后一步会用背景定时任务的方式试读、试推 GitHub,不行会说怎么办;CLAUDE.md 里「版本记录」那一节会换成接 GitHub 的写法,一分钟内程序会自己把它推上 GitHub(电脑要开着)
4. 手机 App 选「有，用我已经有的 repo」,选刚才那个 repo

- 换过去之后,这台电脑照样可以继续自动整理(每次推之前会先跟上 GitHub 上的新内容);不想让电脑整理了,照下面「移除」停掉定时任务
- 程序原本留在 `wiki-origin.git` 的本机备份不会被删,也不必删;`git push` 失败时什么都没变,不用还原,排除问题后再输入一次就好
- 放在知识库文件夹**外面**的原件(默认就是旁边的 `Raw_Sources`)不会上 GitHub,不会跟着过去

### 反过来:手机那边在整理的库,改由这台电脑整理

1. 打开命令窗口(开始功能表搜索「命令提示字符」),用 `git clone https://github.com/<账号>/<repo>.git` 把 repo 下载到电脑(例如放成 `C:\Users\<账号>\LLMWiki\WIKI`)。⚠️ 不要用 GitHub 网页的「Download ZIP」:那样没有版本记录,接不回 GitHub。第一次会跳出 GitHub 的登录窗口,登录后 Windows 会记在凭据管理器
2. 安装 wiki-agent 时,问「你已经有 LLM Wiki 了吗」回答 y、粘贴那个文件夹里的 CLAUDE.md。分支照 GitHub 的默认分支自己读,最后一步会试推
3. PDF、照片这些原件不在 GitHub 上,不会跟着下来;之后新的原件放在知识库旁边的原件文件夹

## 更新

**平常不必自己动手**:程序一天查一次新版,最新版发布满 1 天就自己换上——等正在处理的那一轮做完才换,换完先试读收件箱与知识库,读不到就自己退回原本的版本。每次自动更新另外寄一封信(有设摘要信的话):

- 「wiki-feeder 已自动更新到 …」:成功,信里写这次改了什么
- 「wiki-feeder 有新版 …:这一版要你动手更新」:这一版有要你自己做的步骤,照下面双击 Update.bat
- 「🚨 需要处理｜wiki-feeder 自动更新失败,已退回 …」:已经退回原本的版本、照常在跑,不急着处理

当日摘要的警示出现「自动更新好几天没有查成功」:开机的这几天都没能查新版(关机、没网络的日子不算),可能是自动更新本身出了问题,照下面双击 Update.bat 手动更新一次。

记录在 `%LOCALAPPDATA%\wiki-feeder\logs\update.log`。**不想自动更新**:用记事本打开 `%LOCALAPPDATA%\wiki-feeder\config.toml`,在 `[general]` 那段加一行 `auto_update = false`,存盘。

要马上更新(或信里请你动手时):双击 `C:\wiki-agent` 里的 **Update.bat**。它会到 GitHub 下载新版、换掉程序文件夹里的文件;如果刚好在处理文件,它会等那一轮做完才更新,不会中途砍掉。设置、记录、知识库都不动。

(以前照旧版说明、只下载 Install.bat 一个文件装在 `C:\wiki-feeder` 的,一样双击那里的 Update.bat,它会用 Git 更新。以下的 `C:\wiki-agent` 都换成 `C:\wiki-feeder`。)

## 移除

- **只停掉自动处理**:双击 `C:\wiki-agent` 里的 **Remove-Schedule.bat**。设置、记录、知识库都不动;要再开,重跑 **Install.bat**
- **整个拿掉**:先做上面那步,再删掉 `C:\wiki-agent` 与 `%LOCALAPPDATA%\wiki-feeder`。**你的知识库(`WIKI`、`Raw_Sources`)不在这两个地方,不会被删**。例外:安装时选了「照样用同步文件夹」的,知识库的版本记录在 `wiki-feeder` 文件夹的 `wiki-git` 里,丢掉就没了,要留的话先搬出来

## 出状况时

- **信的主旨开头是「🚨 需要处理」**:打开 PowerShell,打 `cd C:\wiki-agent; claude`,把那封信整封贴给 Claude,请它照 wiki-agent 的规则处理
- **「Claude Code 没登录或登录过期」**:PowerShell 打 `claude` 重新登录,下一轮就会自己接着做
- **Android 的会议助手选不到 Google 云端硬盘**:手机上的「Google 云端硬盘」App 被禁用时,选文件夹的画面完全不会列出云端硬盘。到手机的设置 → 应用程序 → 云端硬盘 → **激活**,再选一次
- **不要自己在知识库里运行 git**(包括请 Claude 帮你 commit):程序只接受它自己验证过的版本,多一笔就会停下来等人
