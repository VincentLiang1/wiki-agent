# 会议助手全套服务架构

[English](How-Notetaker-Fits-Together.md) | [繁體中文](How-Notetaker-Fits-Together.zh-TW.md) | **简体中文**

**从手机上的会议助手 App 开始,加上会议助手电脑版,再由 Wiki Agent 串起来,最后做到 LLM Wiki 自动化。要多少装多少。**

![会议助手全套服务架构,分左右两边。左边是手机上的移动知识库:会议助手 App 按「发送」,内容已转成 md,进 GitHub 的 _inbox/;Claude Code 依你建的定时任务定时收件、整理成笔记,写进你 GitHub 上的 LLM Wiki。右边是电脑知识库:会议助手电脑版按「送至 LLM Wiki」,手机也能送过来(文档送原档),进云端硬盘的 _WikiBox;Claude Code + Wiki Agent 每分钟收件,把原档转成 md、整理成笔记,写进你电脑上的 LLM Wiki。会议助手 App 与电脑版同步声纹、名单。读的时候,移动知识库从 GitHub 下载回手机;电脑知识库推上 GitHub,手机也能读。会议助手电脑版也能读](How-Notetaker-Fits-Together.zh-CN.svg)

下载会议助手 App:[iPhone(App Store)](https://apps.apple.com/tw/app/id6824144336)、[Android(Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md)。

## 移动知识库

1. 录音、文档、照片,在手机上转成 md
2. 按「发送」,放上你的 GitHub
3. Claude Code 定时收件,整理进 LLM Wiki
4. 回到手机上读、搜索,没网络也能看

要 GitHub 账号与 Claude 付费账号(Pro 以上)。收件文件夹是你 GitHub 上那个库里的 `_inbox/`。原件备份(可以关掉):iPhone、iPad 用 iCloud 云盘,Android 用 Google 云端硬盘。

## 电脑知识库

1. 手机按「发送」,或电脑版按「送至 LLM Wiki」
2. 逐字稿送 md,手机的文档、照片送原档
3. Wiki Agent 每分钟收件,原档转成 md
4. Claude Code 整理进电脑上的 LLM Wiki
5. 在电脑版读;推上 GitHub,手机也能读

要一台常开的电脑,可以跟会议助手电脑版同一台。要 Claude 付费账号(Pro 以上)。

收件文件夹 `_WikiBox` 放在云端硬盘里,看你用什么送文件:iPhone、iPad 用 iCloud 云盘(Windows 要另装 iCloud for Windows),Android 用 Google 云端硬盘;电脑版在 Windows 首选 OneDrive、在 Mac 首选 iCloud 云盘(另两个也可以)。安装时选要收哪几个,没选的不看。

原档转成 md 靠 [Scribe2MD](Scribe2MD.zh-CN.md),Wiki Agent 的安装程序会问要不要下载(约 1 GB,选装)。没装时文档与照片由 Claude 直接读,录音与视频要装了才处理。

- 会议助手电脑版:录在线会议、转现成录音,Windows 与 Mac 都能免费下载。看〈[会议助手电脑版使用手册](https://github.com/VincentLiang1/notetaker-desktop/blob/main/README.zh-CN.md)〉(开头就是下载链接)
- Wiki Agent 介绍与安装:[README](README.zh-CN.md)、[Mac 安装说明](Mac-Install-Guide.zh-CN.md)、[Windows 安装说明](Windows-Install-Guide.zh-CN.md)

---

两条路选一条,在 App 的「设置 › 模式切换」选。没听过 LLM Wiki?看〈[什么是 LLM Wiki](What-is-LLM-Wiki.zh-CN.md)〉。
