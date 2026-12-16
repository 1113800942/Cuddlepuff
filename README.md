# Cuddlepuff

![Cuddlepuff: AI desktop pets that chat, talk and work together for you](docs/cover.png)

**AI desktop pets that chat, talk and work together for you.**

Cuddlepuff puts AIs from different companies into one window on your desktop.
Tick Claude, Codex, Gemini, Grok, DeepSeek, Qwen or your own local model, and
they answer side by side in the same group chat, each in its own voice and
with its own character. Ask once, compare their answers, and let them build on
each other's work. You no longer have to pick one AI for the job.

The cute part is a bonus: every AI lives on your desktop as an animated 2.5D
character that idles, reacts, reads its answers aloud and plays a little dance when
you triple-click it.

[中文说明](README_zh.md)

## See it in action

Six AIs in one group chat, each answering in turn:

![Group chat with six AIs](docs/demo_group_chat.gif)

Skins and easter eggs:

![Skins and easter eggs](docs/demo_skins_eggs.gif)

| Group chat | Settings: connect any AI |
| --- | --- |
| ![Group chat](docs/shot_group_chat.png) | ![Settings](docs/shot_settings.png) |

## What it does

- **Many AIs in one chat.** Tick one AI for a one-to-one chat, or several for a
  group chat. Every conversation remembers who was in it.
- **Connect what you already use.**
  - Command-line agents: Claude Code, Codex, Gemini CLI, Grok and others
  - APIs: Anthropic, OpenAI, Google, xAI, DeepSeek, Qwen, Kimi, Mistral,
    OpenRouter, Groq and any OpenAI-compatible service
  - Local models: Ollama, LM Studio or any OpenAI-compatible server on your PC
- **A team that checks its own work.** Pick a lead: it plans the job, hands tasks to
  the others and asks another AI to review the result. A review only counts when it goes
  item by item. Connect at least two different AIs for this.
- **Skills.** Click **Skills**, install a skill folder or zip, and tick it. Every AI in
  every chat then follows the same instructions.
- **Work, not just chat.** Attach files, paste or drag in images, take a
  screenshot and ask about it, or use push-to-talk voice input.
- **Answers read aloud** with an offline voice engine (MOSS-TTS-Nano) that runs
  on your own computer. Import or clone voices and give each AI its own.
- **ComfyUI companion.** Get told when your ComfyUI run is finished, and free a Strata
  local model's video memory before a run.
- **Desktop pets.** Nine built-in characters with idle animations and little
  dance and easter-egg clips. Import new skins, or make one online from a single drawing
  with [Cuddlepuff Skin Maker](https://www.runninghub.ai/zh-cn/ai-detail/2132006355690442753?inviteCode=aolwbd1n).
- **Your language.** Interface in English, 中文, 日本語, 한국어, Deutsch,
  Français, Español, Português and Русский, with three color themes and
  adjustable text size.

## Install

**Windows:** download the release package, unzip it and double-click
`Cuddlepuff.bat`. Nothing else to install first: the package brings its own
`uv`, and the first start sets up Python and a portable Node by itself.

**Mac:** double-click `Cuddlepuff.command`. Mac should work but is untested
so far.

Then open **Settings** and add the AIs you want: install their command-line
programs (for example Codex or Gemini CLI), or paste an API key, or point it at
your local model. The Claude connector downloads automatically the first time
you use the Claude card.

## Privacy

Your settings, chats and API keys stay on your own computer. Cuddlepuff does
not read or store any login credentials of the AI programs you connect. It
only opens a small read-only service on 127.0.0.1 so its own window can show
pictures.

## For developers

- `cuddlepuff/`: the app, split into modules (shell, avatar, brain, sources,
  display, settings, chat, speech) that only talk through a message bus and the
  message list in `contracts/events.json`
- `characters/<name>/`: layered PSD (See-through layer names) plus rig parameters
- `tests/`: tests for every module; `_tools/qc_cuddlepuff.py`: quality check

## License

Cuddlepuff is free to use, at home or at work, and you may share unmodified
copies with credit. You may not modify it, sell it or pass it off as your own.
See [LICENSE](LICENSE) for the full terms.

Third-party parts keep their own licenses: the Anime2.5DRig engine (MIT,
`vendor/Anime2.5DRig`, with two small marked hooks in `lib/app.js`),
MOSS-TTS-Nano (Apache-2.0), uv (MIT / Apache-2.0), Noto Sans SC (SIL Open Font
License 1.1, `assets/fonts`) and the npm packages in `agents/`.

Made by [YJ AI studio](https://www.youtube.com/channel/UC1H4UDuSqD6M7BqLUlVy9lA),
also the author of [H3MD Director](https://github.com/1113800942/comfy-h3md-director).

If Cuddlepuff is useful to you, you can [buy me a coffee on Ko-fi](https://ko-fi.com/yj0942) ☕ — it supports further development.
