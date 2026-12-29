# 口播陪练 · Script Rehearsal

平时聊得挺好，一开机就像在念稿？把口播稿交给 AI，先聊出你想说的话，再趁着这个感觉拍下来。

## 用 Skills CLI 安装

```sh
npx skills add Laohu-huangyou/laohuhuangyou-script-rehearsal --skill laohuhuangyou-script-rehearsal
```

也可以告诉支持安装技能的 AI 助手「请从 Laohu-huangyou/laohuhuangyou-script-rehearsal 安装 laohuhuangyou-script-rehearsal」。

## 手动安装或直接对话

- **普通 AI 对话**　打开 [直接上传版](./口播陪练-直接上传版.txt)，下载后和稿件一起发给 AI，也可以复制全文到对话里。
- **Codex**　下载 [技能安装包](./口播陪练.zip)，解压后将整个 `laohuhuangyou-script-rehearsal` 文件夹放到 `~/.codex/skills/` 下。新开对话，附上稿件并输入下面这句话。

> 请用 $laohuhuangyou-script-rehearsal 陪我边聊边拍。一次问一个问题，找到感觉就给我这段完整原文，等我拍好再继续。

## 拍摄时怎么用

AI 先读完整篇稿子，再从一个具体场景问起。比如你写了“这件事让我改变了对加班的看法”，它可能会问“那天发生了什么，让你觉得今天得早点回家？”

像和朋友聊天一样回答就行。等你说清楚自己的想法，AI 会把你的回答和原文联系起来，给出本段完整台词和一条拍摄建议。你自己操作相机，录完再告诉它进度。

| 你可以说 | 接下来 |
| --- | --- |
| 这句我不认同 | 一起找出原稿和你真实想法的差别 |
| 这段像在背书 | 留在这一段，换个具体听众再试 |
| 拍好了 | 进入下一段 |
| 今天只想练，不拍 | 切换到试讲 |
| 给我整篇开拍卡 | 快速回顾主线和关键转折 |

这里提供的是 AI 对话指令。只有文字时，AI 可以帮你梳理意思、建议节奏，无法听出实际语气。请把稿件发到自己的 AI 对话里，避免把私人稿件贴到公开的 GitHub Issue。
