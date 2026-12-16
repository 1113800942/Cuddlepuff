# Cuddlepuff 抱抱小毛团

![Cuddlepuff：会聊天、会说话、还能一起帮你干活的 AI 桌宠](docs/cover.png)

**会聊天、会说话、还能一起帮你干活的 AI 桌宠。**

Cuddlepuff 把不同公司的 AI 放进桌面上的同一个窗口。勾上 Claude、Codex、Gemini、
Grok、DeepSeek、通义千问，或者你自己的本地模型，它们就在同一个群聊里一起回答，
每个都有自己的声音和形象。问一次就能对比几家的答案，让它们接着彼此的思路往下做，
不用再纠结这件事该交给哪一家。

可爱只是附带的：每个 AI 都是桌面上一个会动的 2.5D 小角色，会待机、会做表情、
会把回答念出来，连点三下还会跳一小段舞。

[English](README.md)

## 效果演示

六个 AI 在同一个群聊里轮流回答：

![六个 AI 的群聊](docs/demo_group_chat.gif)

皮肤和彩蛋：

![皮肤和彩蛋](docs/demo_skins_eggs.gif)

| 群聊 | 设置：接入各家 AI |
| --- | --- |
| ![群聊](docs/shot_group_chat.png) | ![设置](docs/shot_settings.png) |

## 能做什么

- **多个 AI 一个群聊。** 勾一个就是单聊，勾几个就是群聊，每段对话都记得当时有谁在。
- **接你已经在用的 AI。**
  - 命令行智能体：Claude Code、Codex、Gemini CLI、Grok 等
  - API：Anthropic、OpenAI、Google、xAI、DeepSeek、通义千问、Kimi、Mistral、
    OpenRouter、Groq，以及任何 OpenAI 兼容的服务
  - 本地模型：Ollama、LM Studio，或你电脑上任何 OpenAI 兼容的服务
- **分工干活，互相审核。** 选一个领头：它定计划、派活，再请另一家 AI 审核。审核必须逐条写清楚才算数。
  要用这个，至少接两个不同的 AI。
- **技能。** 点 **技能**，装上技能文件夹或压缩包，勾上就行。所有对话里的每个 AI 都按同一套规矩做事。
- **能干活，不只是聊天。** 可以加附件、粘贴或拖入图片、截图提问，也可以按住快捷键说话。
- **回答会念出来。** 用的是在你自己电脑上运行的离线语音（MOSS-TTS-Nano）。
  可以导入或克隆声音，给每个 AI 配上自己的嗓音。
- **ComfyUI 陪跑。** ComfyUI 跑完了会告诉你；跑图前还能腾出 Strata 本地模型占的显存。
- **桌面宠物。** 自带九个角色，有待机小动作和跳舞彩蛋。可以导入新皮肤，也可以只传一张图，
  用 [Cuddlepuff 皮肤生成](https://www.runninghub.ai/zh-cn/ai-detail/2132006355690442753?inviteCode=aolwbd1n)
  在线做一个。
- **界面语言。** 中文、English、日本語、한국어、Deutsch、Français、Español、Português、
  Русский 九种语言，三套配色，字号可调。

## 安装

**Windows：** 下载安装包，解压后双击 `Cuddlepuff.bat`。什么都不用先装：包里带了 `uv`，
第一次启动会自动装好 Python 环境和便携 Node。

**Mac：** 双击 `Cuddlepuff.command`。Mac 理论支持、未实测。

然后打开 **设置**，加上你想用的 AI：装好它们的命令行程序（比如 Codex、Gemini CLI），
或者填 API 密钥，或者指向你的本地模型。Claude 卡片的连接程序会在你第一次用到它时自动下载。

## 隐私

你的设置、聊天记录和 API 密钥都只存在你自己的电脑上。Cuddlepuff 不读取、不保存你连接的
那些 AI 程序的任何登录凭证，只在本机 127.0.0.1 上开一个只读小服务，给自己的窗口显示图片。

## 开发者

- `cuddlepuff/`：程序本体，分成几个模块（shell、avatar、brain、sources、display、
  settings、chat、speech），模块之间只经消息总线和 `contracts/events.json` 里的消息清单说话
- `characters/<角色>/`：分层 PSD（See-through 图层命名）加骨骼参数
- `tests/`：每个模块的测试；`_tools/qc_cuddlepuff.py`：质检程序

## 协议

Cuddlepuff 可以免费使用，在家在公司都行，也可以注明作者后原样转发。
不能修改、不能拿去卖、不能说成是你自己做的。完整条款见 [LICENSE](LICENSE)（以英文为准）。

第三方部分保留各自的协议：Anime2.5DRig 引擎（MIT，`vendor/Anime2.5DRig`，只在
`lib/app.js` 加了两处标明的小钩子）、MOSS-TTS-Nano（Apache-2.0）、uv（MIT / Apache-2.0）、
思源黑体（SIL Open Font License 1.1，`assets/fonts`），以及 `agents/` 里的 npm 包。

作者：[YJ AI studio](https://www.youtube.com/channel/UC1H4UDuSqD6M7BqLUlVy9lA)，
也是 [H3MD 导演台](https://github.com/1113800942/comfy-h3md-director) 的作者。

觉得好用的话，可以在 [Ko-fi 请我喝杯咖啡](https://ko-fi.com/yj0942) ☕，支持后续开发。
