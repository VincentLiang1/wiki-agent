# 会议助手全套服务架构

[English](How-Notetaker-Fits-Together.md) | [繁體中文](How-Notetaker-Fits-Together.zh-TW.md) | **简体中文**

**从手机上的会议助手 App 开始,加上会议助手电脑版,再由 Wiki Agent 串起来,最后做到 LLM Wiki 自动化。分三层,要多少装多少。**

![会议助手全套服务架构:会议助手 App(内含移动版 Scribe2MD)与电脑版同步声纹、名单。第 3 层两条路选一条:移动知识库是手机按「送上 GitHub」,文件进 GitHub 的 _inbox/,手机 Claude 依你建的调度任务定时收件,写进你 GitHub 上的 LLM Wiki;电脑知识库是手机按「发送」或电脑版按「送至 LLM Wiki」,文件进云端硬盘的 _WikiBox,Wiki Agent + Scribe2MD 每分钟收件、转文字,写进你电脑上的 LLM Wiki。两边的 LLM Wiki 都从 GitHub 下载到会议助手 App 的阅读器里读、搜索](How-Notetaker-Fits-Together.zh-CN.svg)

## 第 1 层:只要手机

- 录音、分出讲者、产生逐字稿
- 不上网 AI 整理成会议记录草稿
- 分享给同事,或交给 ChatGPT、Claude

下载:[iPhone(App Store)](https://apps.apple.com/tw/app/id6824144336)、[Android(Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md)。

## 第 2 层:加上电脑版

- 在电脑上录在线会议、转现成录音
- Word、PDF、演示文稿转成 AI 好读的 md
- 声纹与名单跟手机同步

免费下载,Windows 与 Mac 都有:看〈[会议助手电脑版使用手册](https://github.com/VincentLiang1/notetaker-desktop/blob/main/README.zh-CN.md)〉(开头就是下载链接)。

## 第 3 层:自动进知识库

- 两条路选一条,在 App 的「设置 › 模式切换」选
- 跟旧数据连起来,越用越完整

> **即将推出**:移动知识库与在手机上读 LLM Wiki 是会议助手 App 2.0.0 的新功能,还没上架;现在能用的是电脑知识库。

没听过 LLM Wiki?看〈[什么是 LLM Wiki](What-is-LLM-Wiki.zh-CN.md)〉。

### 移动知识库:不用电脑(即将推出)

- 录音、文档、照片在手机转成 md,送上你的 GitHub
- Claude 定时收件,整理进你的 LLM Wiki
- 原件备份在云端(可以关掉):iPhone、iPad 用 iCloud 云盘,Android 用 Google 云端硬盘

要 GitHub 账号与 Claude 付费账号(Pro 以上)。收件文件夹是你 GitHub 上那个库里的 `_inbox/`。

### 电脑知识库:要一台常开的电脑

- 手机按「发送」,电脑上的 Wiki Agent 收件
- 录音、文档转成文字,整理进你的 LLM Wiki
- 跟第 2 层可以是同一台电脑,也可以另用一台常开的电脑

要一台常开的电脑(可以就是装电脑版那台)与 Claude 付费账号(Pro 以上)。收件文件夹 `_WikiBox` 放在云端硬盘里,看你用什么送文件:iPhone 用 iCloud 云盘、Android 用 Google 云端硬盘;电脑版在 Windows 首选 OneDrive、在 Mac 首选 iCloud 云盘(另两个也可以)。安装时选要收哪几个,没选的不看。Wiki Agent 每分钟看一次收件文件夹。

Wiki Agent 的安装程序会问要不要下载 Scribe2MD(约 1 GB,选装)。没装时文档与照片由 Claude 直接读,录音与视频要装了才处理。

- Wiki Agent 介绍与安装:[README](README.zh-CN.md)、[Mac 安装说明](Mac-Install-Guide.zh-CN.md)、[Windows 安装说明](Windows-Install-Guide.zh-CN.md)

### 在手机上读 LLM Wiki(即将推出)

- 首页底部的「LLM Wiki」:索引、搜索、看页面
- 读的是 GitHub 上的 LLM Wiki,两条路都能读
- 电脑知识库要先把 LLM Wiki 推上 GitHub
- 唯读,不会改你的库;下载过的没网络也能看

## Scribe2MD 是什么

- 把录音、文档转成 md 的核心
- 手机也有移动版:录音、文档、照片直接在手机上转
- 电脑版已经包含，要转文件、或在 Claude Code 用 doc2md 技能就装电脑版
- Wiki Agent 自动安装、自动更新，不用自己装

能转哪些格式、怎么取得:看〈[Scribe2MD](Scribe2MD.zh-CN.md)〉。
