# wiki-agent

[English](README.md) | [繁體中文](README.zh-TW.md) | **简体中文**

**手机按下记录,知识库自己长出一页。**

wiki-agent 是一支在你电脑上常驻的小程序,替你照 Andrej Karpathy 的「LLM Wiki」做法维护个人知识库(没听过 LLM Wiki?看〈[什么是 LLM Wiki](What-is-LLM-Wiki.zh-CN.md)〉):

1. 你在手机上把录音、白板照片、扫描件、Office 文件丢进云端硬盘的 `_WikiBox` 文件夹(iPhone 用 iCloud 云盘、Android 用 Google 云端硬盘)
2. 电脑上的 wiki-agent 每分钟看一次:把文件收进原件文件夹 `Raw_Sources`,录音与文档先转成文字(用 Scribe2MD,安装程序可以帮你下载;选装:没装时文档与照片由 Claude 直接读,录音与视频要装了才处理)
3. 用你自己的 Claude Code,照你知识库里的 `CLAUDE.md` 规则把它编进 `WIKI/Wiki_Pages/`:新建页面或补进既有的页、更新目录 `index.md`
4. 程序检查过才记成一个版本(git,由程序代管,你不用学)。每天寄一封摘要信告诉你处理了什么

你只做两件事:**丢文件**、**看摘要**。有错就打开 Claude Code 说是哪一笔要退回。

> **文件绝不会丢**:搬文件一律先拷贝、比对内容一致才删来源;任何一步失败就留着原文件,下一轮再试。

wiki-agent 是「会议助手」全套的第 3 层:手机上的会议助手 App 负责录音与逐字稿、会议助手电脑版负责在电脑上录音与转文件,wiki-agent 把它们送来的东西整理进你的知识库。三者怎么串起来见〈[会议助手全套服务架构](How-Notetaker-Fits-Together.zh-CN.md)〉。

没有常开的电脑?会议助手 App 2.0.0 起(即将推出)也可以改走「移动知识库」:手机直接送上你的 GitHub,由云端 Claude 定时整理,不用 wiki-agent。两条路的差别也在同一份说明里。

下载:手机 App「会议助手」[iPhone(App Store)](https://apps.apple.com/tw/app/id6824144336)、[Android(Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md);会议助手电脑版看〈[会议助手电脑版使用手册](https://github.com/VincentLiang1/notetaker-desktop/blob/main/README.zh-CN.md)〉(开头就是下载链接)。

## 需要什么

| | Mac | Windows |
| --- | --- | --- |
| 电脑 | Apple 芯片的 Mac,要常开着(可以就是装会议助手电脑版那台) | Windows 10／11,其他同左 |
| 手机 | iPhone(用 iCloud 云盘传文件)或 Android(电脑装「Google 云端硬盘电脑版」) | iPhone(电脑装 iCloud for Windows)或 Android(电脑装「Google 云端硬盘电脑版」) |
| Claude | 自己的 Claude 订阅(Pro 或 Max),装好 Claude Code 并登录 | 同左 |
| 转写(选装) | Scribe2MD,约 1 GB,安装程序会问要不要下载(是什么:〈[Scribe2MD](Scribe2MD.zh-CN.md)〉) | 同左 |
| 摘要信(可不设) | Gmail + 应用专用密码 | 同左 |

知识库的摆法:一个文件夹底下并排 `WIKI/`(知识库本体,里面有规则文件 `CLAUDE.md` 与笔记)与 `Raw_Sources/`(原始数据),图解见〈[什么是 LLM Wiki](What-is-LLM-Wiki.zh-CN.md)〉的「知识库长什么样子?」。**还没有也没关系**:安装时直接按 Enter,程序会帮你建好文件夹,并请 Claude 写好 `CLAUDE.md`;已经有的知识库照原本的用,不会覆盖。

## 安装

- **Mac**:看 [Mac-Install-Guide.zh-CN.md](Mac-Install-Guide.zh-CN.md)。下载 [wiki-agent-mac.zip](https://github.com/VincentLiang1/wiki-agent/releases/latest/download/wiki-agent-mac.zip)、解开,把 wiki-agent 拖进「应用程序」再双击(已签名公证)。备用:打开「终端」粘贴一行:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/VincentLiang1/wiki-agent/main/install.sh | bash
  ```
- **Windows**:看 [Windows-Install-Guide.zh-CN.md](Windows-Install-Guide.zh-CN.md)。下载 `Install.bat`,双击

安装会一题一题问(每题都有默认答案,大多直接按 Enter),最后装好每分钟自动跑的定时任务。第一题选语言:繁体中文、简体中文或 English,之后的问题、摘要信、警示与新建的知识库都用那个语言。

## 要知道的事

- **你的数据会送到 Anthropic 的 API**:摄入时 Claude 会读源文件(含照片)。跟你平常用 Claude 一样,用的是你自己的账号与额度;一笔摄入大约 US$0.3～1
- **Claude 的权限给到最小**:只能读文件、改知识库里的页;不能删文件、不能搬原件、不能自己 commit 或推送。改完由程序检查——原件少了、页面被大量删减、留下奇怪的文件,就整个停下来寄信等你看
- **版本记录由程序代管**:不要自己在知识库里运行 git(多一笔程序没验证过的 commit,自动摄入就会停住)。手动改的页直接存盘就好,下次摄入前程序会先存成一笔「手动修改快照」
- 程序的设置与记录在 `~/Library/Application Support/wiki-feeder/`(Mac)或 `%LOCALAPPDATA%\wiki-feeder\`(Windows),看 log 就看里面的 `logs/feeder.log`

## 著作权

Copyright © 2026 Vincent Liang. **All rights reserved.**

这份代码公开是为了让朋友方便安装,**不是开源软件**:没有授予任何拷贝、修改、散布或商业使用的权利。个人自用请直接照安装说明装;其他用途请先联系作者。
