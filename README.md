# ListenHub Audio Drama Skill (`listenhub-audio-drama`)

[English README](./README.en.md)

一个开源的 AI Agent Skill（v2.0）：**优先调用 ListenHub SeedAudio 1.5 (`listenhub-voice-1.5`) OpenAPI**，并在未配置 API Key 时无缝支持 **Cola 等 Agent 宿主内置的 TTS / 配乐 / 生图能力**或用户自带素材，通过**声明式电影舞台引擎（零手写 JS）**与本地 Chrome CDP + FFmpeg，将小说章节、历史故事或剧本低成本直出为 **1080p 广播漫剧视频**。

---

## 实拍样片 · 《明朝那些事儿：朱重八开局》（水墨皮影 · 72 秒 1080p30）

[![明朝那些事儿 · 朱重八开局 水墨皮影广播漫剧样片（点击在 X 观看完整视频）](./docs/demo-ming-preview.jpg)](https://x.com/oran_ge/status/2127752200642560069)

> 点击上方封面图观看完整成片：[在 X 上观看《明朝那些事儿》样片](https://x.com/oran_ge/status/2127752200642560069)  
> *(小贴士：GitHub Markdown 会过滤外部 `<iframe>` 嵌入。推上 GitHub 后，如需直接在 README 页面内联播放视频，也可把本地 MP4 直接拖进 GitHub Issue/README 编辑框生成 `user-attachments` 原生视频播放器替换此处。)*

---

## 为什么选择 v2.0？

| 痛点 | v2.0 解决方案 |
| --- | --- |
| 视频大模型逐镜生成太贵、人物脸崩、字幕口型难控 | **SeedAudio 1.5 一轨直出声音（含表演/环境声/拟音/配乐）+ Seedream 5.5 静态分层图 + 确定性代码运镜**，人物、字迹、时长 100% 可控且本地免费重渲 |
| 没有配 ListenHub API Key 的 Cola 用户被拦在门外 | **三路自动媒体路由**：有 `LISTENHUB_API_KEY` 优先走 SeedAudio 1.5 API；未配 Key 时可直接使用 Cola 等宿主内置的 TTS / 音乐 / 生图能力（无缝对接 `mix_audio.py`）；也支持自带音频图片直接渲染 |
| 轻量快模型（如 DeepSeek Flash）手写动效 JS 容易翻车黑屏 | **声明式电影引擎**：把镜头推拉/震动、多人站位+自动脚底落地阴影、6 种确定性粒子（落叶/雪/火星/雨/虫群/微尘）、全屏/卷宗特写卡、节拍闪切全做成 `drama.json` 积木——**90% 短片零手写 JS 一遍出片** |
| 长旁白字幕糊满三行、断图或场景漏挂载直到渲完才发现 | 内置**自动长字幕切句（默认 ≤ 24 字）** + **渲染前视觉守卫**（自动拦下空挂载、黑屏、断链图片，并监测字幕行数） |

---

## 模型适配建议

- **快模型 / 轻量模型（如 DeepSeek Flash 等）**：完全可用！只需写脚本、出图、照着 `examples/starter-ink-shadow/drama.json` 填声明式 JSON，不写一行 JavaScript 就能稳出《明朝那些事儿》85%–90% 的电影质感。
- **旗舰模型（如 Neon / Claude / GPT 旗舰等）**：同样默认走声明式引擎，有需要做分屏或几何特效的场景再按需加 `window.CUSTOM_SCENES[sceneId]` 冲 100 分。

---

## 获取 ListenHub API Key（Route 1 首选）

本仓库**不包含任何密钥**。

- **使用 Route 1（推荐，SeedAudio 1.5 一轨直出）**：登录你自己的 [ListenHub](https://listenhub.ai/) 账号，在设置页 **API Keys** 创建个人 Key（`lh_sk_...`），并在终端配置环境变量（**切勿提交到 Git**）：
  ```bash
  export LISTENHUB_API_KEY="lh_sk_your_personal_key_here"
  ```
  也自动兼容官方 CLI 配置路径 `~/.config/listenhub/openapi.json`。
- **使用 Route 2（免 Key 开箱即用）**：如果你正在使用 **Cola** 或其他自带内置语音/音乐/生图能力的 Agent，无需配置 Key，直接让 Agent 按 `SKILL.md` 的 Route 2 调用宿主内置能力即可产出同款成片。

---

## 环境要求与安装

本地依赖：Python 3.9+、`Pillow`、`numpy`、`ffmpeg`/`ffprobe`、Google Chrome / Chromium。

```bash
pip install Pillow numpy
python3 scripts/check_env.py
```

将本仓库克隆或软链接到你的 Agent skills 目录即可生效，兼容 Cola、Claude Code、Codex、Cursor 等遵循 Agent Skills 规范的客户端：

```bash
git clone https://github.com/marswaveai/listenhub-audio-drama.git
```

---

## 5 分钟快速上手

直接参考仓库自带的 30 秒黄金范本 [`examples/starter-ink-shadow/`](./examples/starter-ink-shadow/)：

```bash
# 1. 初始化工程（内置 7 套画风：copperplate / ink-shadow / papercut / storybook-cel / noir-manga / woodcut / oil-storybook）
python3 scripts/init_project.py init my-drama \
  --title "明朝那些事儿" \
  --subtitle "朱重八开局" \
  --style ink-shadow

# 2. 校验 SeedAudio 1.5 导演脚本（<=1400 字、时间轴连续性、语速密度）
python3 scripts/script_builder.py lint-seedaudio examples/starter-ink-shadow/prompts/seedaudio-part1.txt

# 3A. Route 1：估价并调用 ListenHub SeedAudio 1.5 一轨直出音频 + 云端词级对齐（自动拆长字幕）
python3 scripts/listenhub_voice.py estimate --model listenhub-voice-1.5 --duration 32
python3 scripts/listenhub_voice.py generate \
  --text-file my-drama/prompts/seedaudio-part1.txt \
  --duration-hint 32 --out my-drama/audio/master.mp3
python3 scripts/listenhub_voice.py transcribe my-drama/audio/master.mp3 --out my-drama/tools/transcript.json
python3 scripts/align_audio.py \
  --audio my-drama/audio/master.mp3 \
  --script my-drama/prompts/part1.txt \
  --listenhub-transcript my-drama/tools/transcript.json \
  --max-caption-chars 24 \
  --output my-drama/tools/timing.json

# 3B. Route 2（无 API Key，使用 Cola 等宿主内置 TTS + BGM）：
# python3 scripts/mix_audio.py --plan my-drama/tools/mix_plan.json --output my-drama/audio/master.m4a --timing my-drama/tools/timing.json

# 4. 生成分层图（Route 1 用 listenhub_image.py，Route 2 用宿主内置生图），然后抠图描边
python3 scripts/prep_assets.py my-drama/tools/prep.json --out-dir my-drama/assets/img
python3 scripts/prep_assets.py --preview my-drama/assets/img/pose_*.png --preview-out my-drama/review/alpha-check.png

# 5. 填好声明式 drama.json（无需写 JS）→ 同步 → 校验确定性 → 渲染 1080p30 MP4
python3 scripts/init_project.py sync my-drama
python3 scripts/render_video.py --project my-drama --snapshot-at 0,5,18 --snapshot-dir my-drama/review
python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,20
python3 scripts/render_video.py \
  --project my-drama \
  --audio my-drama/audio/master.mp3 \
  --output my-drama/output-1080p.mp4 \
  --fps 30
```

---

## 目录结构

```text
listenhub-audio-drama/
├── SKILL.md                      # Agent Skill 规范入口（三路自动路由 + 声明式优先）
├── README.md / README.en.md      # 中英文文档（含《明朝那些事儿》样片）
├── LICENSE                       # MIT License
├── docs/demo-ming-preview.jpg    # 《明朝那些事儿》样片点击预览封面
├── examples/starter-ink-shadow/  # 30 秒声明式零 JS 黄金样板工程
├── assets/                       # 7 套画风配置 + 声明式电影舞台引擎 v2.0 + HTML 模板
├── references/                   # ListenHub API、SeedAudio 提示词、分层美术、动效与画风手册
├── scripts/
│   ├── listenhub_client.py       # 零依赖 OpenAPI 客户端与安全鉴权加载
│   ├── listenhub_voice.py        # SeedAudio 1.5 生成/视频配音/翻配/分轨/恢复/云端 ASR
│   ├── listenhub_image.py        # Seedream 5.5 / Nano Banana / GPT-Image 生图
│   ├── script_builder.py         # {{起~止}} 原文校验 + SeedAudio 1.5 Linter + 长字幕自动切句
│   ├── align_audio.py            # ListenHub ASR -> Whisper -> RMS 三级对齐
│   ├── mix_audio.py              # Route 2 分句混音、BGM 侧链压低与自动切句
│   ├── prep_assets.py            # 四边泛洪抠图、封闭孔洞清除、纸偶描边投影、棋盘格预览
│   ├── init_project.py           # 工程脚手架与 drama-data.js 同步
│   ├── render_video.py           # Chrome CDP + FFmpeg 管道渲染（含防黑屏/防断图/字幕守卫）
│   └── check_env.py              # 本地环境与路由体检
└── tests/
    └── test_pipeline.py          # 全套自动化测试（含密钥零泄露审计）
```

## 运行测试

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT License — see [LICENSE](./LICENSE).
