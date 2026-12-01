# ListenHub Audio Drama Skill (`listenhub-audio-drama`)

[English README](./README.en.md)

一个开源的 AI Agent Skill：**优先调用 ListenHub SeedAudio 1.5 (`listenhub-voice-1.5`) API**，搭配 **ListenHub Seedream 5.5** 静态分层美术、**ListenHub 云端词级 ASR 对齐**与**本地确定性 HTML/JS 舞台引擎 + Chrome CDP / FFmpeg 渲染**，将小说章节、历史故事或剧本低成本直出为 **1080p 广播漫剧视频**。

> **为什么不用视频大模型逐镜生成？**  
> 音频先由 SeedAudio 1.5 一轨直出（多角色情绪演绎 + 环境声 + 拟音 SFX + 配乐），画面只需几张 Seedream 5.5 静态分层图与角色立绘，其余全部由纯时间函数代码驱动运镜、视差、粒子、字幕与音效卡，成本大幅下降且人物、字迹、时长 100% 稳定可控。

---

## 核心特性

- **SeedAudio 1.5 优先（一轨直出广播剧）**：默认直连 ListenHub OpenAPI `POST /v1/listenhub-voice/generate`（`model: "listenhub-voice-1.5"`），支持单次最长 **360 秒**、最多 **6 个参考音色**，以及视频重配音（`reference_video`）、30 语种翻配（`dubbing`）、音频分轨（`separate`）与失败产物免费恢复（`/retry`）。
- **同一把 Key 串齐视觉与对齐**：
  - `scripts/listenhub_image.py`：默认调用 ListenHub `seedream-5-5` 生成背景、特写与人物定妆图，本地参考图自动 base64 内嵌直传（最多 10 张参考图），保证跨镜人物一致。
  - `scripts/listenhub_voice.py transcribe` + `scripts/align_audio.py`：优先使用 ListenHub 云端词级转写（`/v1/audio-transcriptions`）拿毫秒级对齐；未联网时无缝降级至本地 `whisper-cli` 或零依赖 50ms RMS 包络动态规划对齐。
- **7 套内置剧场画风**：铜版画纸偶剧场（默认 `copperplate`）、水墨皮影（`ink-shadow`）、彩色剪纸（`papercut`）、明亮绘本（`storybook-cel`）、黑白网点漫画（`noir-manga`）、表现主义木刻（`woodcut`）、古典厚涂油画（`oil-storybook`）。
- **确定性纯时间函数渲染 + 防黑屏守卫**：`render_video.py` 通过 Chrome DevTools Protocol 逐帧直喂 FFmpeg 管道，自带正倒序像素差确定性校验（`≤ 2/255`）与**渲染前自动防空挂载/防黑屏守卫**。
- **纯开源、零平台锁定、零第三方 HTTP 依赖**：全部 OpenAPI 脚本仅使用 Python 3 标准库，兼容 Claude Code、Codex、Cola、Cursor 等任何遵循 Agent Skills 规范的客户端。

---

## 获取 ListenHub API Key（安全配置）

本仓库**不包含任何密钥**。使用前请前往你自己的 **ListenHub 账号**获取个人 API Key：

1. 登录 [ListenHub](https://listenhub.ai/)，进入账号设置中的 **API Keys** 页面创建并复制你的 Key（通常以 `lh_sk_` 开头）。
2. 在本地终端设置环境变量（推荐写入 `~/.zshrc` 或 `~/.bashrc`，**切勿提交到任何 Git 仓库**）：

```bash
export LISTENHUB_API_KEY="lh_sk_your_personal_key_here"
```

也可以兼容官方 ListenHub CLI 的配置文件路径 `~/.config/listenhub/openapi.json`（运行 `listenhub openapi config set-key` 生成）。

---

## 环境要求与安装

### 1. 本地依赖

- Python 3.9+
- `Pillow`、`numpy`：`pip install Pillow numpy`
- `ffmpeg` / `ffprobe`
- Google Chrome / Chromium（用于无头 CDP 渲染）

检查环境与 Key 状态（Key 仅脱敏显示）：

```bash
python3 scripts/check_env.py
```

### 2. 作为 Agent Skill 安装

克隆或复制本仓库到你的 Agent skills 目录，例如：

```bash
git clone https://github.com/<your-org>/listenhub-audio-drama.git
# 按你的 Agent 平台放入对应 skills 目录，或建立软链接
```

---

## 5 分钟快速上手

```bash
# 1. 初始化工程（可选 7 种画风之一）
python3 scripts/init_project.py init my-drama \
  --title "明朝那些事儿" \
  --subtitle "朱重八开局" \
  --style ink-shadow

# 2. 校验 SeedAudio 1.5 导演脚本（<=1400字、语速密度、时间轴）
python3 scripts/script_builder.py lint-seedaudio my-drama/prompts/seedaudio-part1.txt

# 3. 估价并调用 ListenHub SeedAudio 1.5 API 一轨直出音频
python3 scripts/listenhub_voice.py estimate --model listenhub-voice-1.5 --duration 60
python3 scripts/listenhub_voice.py generate \
  --text-file my-drama/prompts/seedaudio-part1.txt \
  --duration-hint 60 \
  --out my-drama/audio/master.mp3

# 4. 云端词级转写 + 原文逐字对齐
python3 scripts/listenhub_voice.py transcribe my-drama/audio/master.mp3 \
  --out my-drama/tools/transcript.json
python3 scripts/align_audio.py \
  --audio my-drama/audio/master.mp3 \
  --script my-drama/prompts/part1.txt \
  --listenhub-transcript my-drama/tools/transcript.json \
  --output my-drama/tools/timing.json

# 5. 同 Key 调用 Seedream 5.5 生成分层背景与角色立绘（支持本地定妆图参考）
python3 scripts/listenhub_image.py generate \
  --prompt "水墨皮影风格，角色三视图定妆，纯白背景，无文字" \
  --ratio 1:1 --size 2K --out my-drama/raw/sheet-hero.png
python3 scripts/listenhub_image.py generate \
  --prompt "水墨皮影风格，全身站立纸偶，纯白背景，无文字" \
  --ref my-drama/raw/sheet-hero.png \
  --ratio 3:4 --size 2K --out my-drama/raw/pose-hero.png

# 6. 抠图描边、同步数据、审片校验并渲染 1080p30 MP4
python3 scripts/prep_assets.py my-drama/tools/prep.json --out-dir my-drama/assets/img
python3 scripts/init_project.py sync my-drama
python3 scripts/render_video.py --project my-drama --snapshot-at 0,5,18,35 --snapshot-dir my-drama/review
python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,25,40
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
├── SKILL.md                  # Agent Skill 规范入口
├── README.md / README.en.md  # 中英文文档
├── LICENSE                   # MIT License
├── assets/                   # 7 套画风配置 + 确定性舞台引擎 + HTML 舞台模板
├── references/               # ListenHub API、SeedAudio 提示词、分层美术、动效与画风手册
├── scripts/
│   ├── listenhub_client.py   # 零依赖 OpenAPI 客户端与安全鉴权加载
│   ├── listenhub_voice.py    # SeedAudio 1.5 生成/视频配音/翻配/分轨/恢复/云端 ASR
│   ├── listenhub_image.py    # Seedream 5.5 / Nano Banana / GPT-Image 生图
│   ├── script_builder.py     # {{起~止}} 原文填充校验 + SeedAudio 1.5 Linter
│   ├── align_audio.py        # ListenHub ASR -> Whisper -> RMS 三级对齐
│   ├── mix_audio.py          # 备选分句混音与 BGM 侧链压低
│   ├── prep_assets.py        # 四边泛洪抠图、纸偶描边投影、棋盘格预览
│   ├── init_project.py       # 工程脚手架与 drama-data.js 同步
│   ├── render_video.py       # Chrome CDP + FFmpeg 管道渲染与防黑屏守卫
│   └── check_env.py          # 本地环境与 Key 状态体检
└── tests/
    └── test_pipeline.py      # 完整自动化测试（含密钥零泄露审计）
```

## 运行测试

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT License — see [LICENSE](./LICENSE).
