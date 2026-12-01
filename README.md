# ListenHub Audio Drama

[English](./README.en.md)

给它一段小说章节、历史故事或对话剧本，就能做成一条完整的 **1080p 广播漫剧短片**——带多角色情绪表演、环境声、拟音音效、配乐、同步字幕和分层镜头动画。

它不靠视频大模型逐镜硬算，而是把声音和画面拆开做：声音交给 **ListenHub SeedAudio 1.5** 一轨直出（台词表演、音效、配乐一次成型），画面只需要几张 **Seedream 5.5** 静态分层插画和角色立绘，剩下的镜头推拉、人物呼吸、落叶飘雪、特写切入和字幕全由本地舞台引擎按时间轴精准驱动，最后直接渲染成 1080p MP4。花几张静态图的成本，换来人物不崩脸、字幕不乱码、每一秒节奏都可控的成片。

## 先看成片：《明朝那些事儿 · 朱重八开局》

[![明朝那些事儿 · 朱重八开局 水墨皮影广播漫剧样片](./docs/demo-ming-preview.jpg)](https://x.com/oran_ge/status/2127752200642560069)

点开封面即可观看完整 72 秒水墨皮影成片：[在 X 上观看样片](https://x.com/oran_ge/status/2127752200642560069)

## 怎么用？三种方式都能跑

你不需要被某一种配置卡住，按手里现有的条件直接开跑就行：

1. **有 ListenHub API Key（推荐，效果最好）**  
   直接调用 ListenHub SeedAudio 1.5 一轨生成多角色广播剧与音效配乐（单次最长 6 分钟、最多 6 个参考音色），同一把 Key 搞定云端词级字幕对齐和 Seedream 5.5 分层生图。
2. **用 Cola 等自带语音和生图能力的 Agent（免配 Key）**  
   如果你手头还没配 ListenHub API Key，直接用宿主自带的配音、配乐和生图能力出素材，照样走同一套混音、抠图和本地舞台渲染流程出片。
3. **手里已经有音频或图片**  
   比如已经在 ListenHub 网页做好了音频，直接丢进来，脚本自带零依赖的声波包络对齐，也能直接配画面渲染成视频。

## 内置能力一览

- **开箱自带 7 套剧场画风**：铜版画纸偶剧场（默认）、水墨皮影、彩色剪纸、明亮绘本、黑白网点漫画、表现主义木刻、古典厚涂油画。每套都锁死了画风提示词、配色板、字幕样式和纸偶描边投影。
- **不挑大模型，不用手写动画代码**：镜头推拉与震动、双人站位、脚底落地阴影、人物呼吸与换姿回弹、6 种环境粒子（落叶、雪、火星、雨、虫群、微尘）、全屏与画中画特写、节拍闪切全都可以直接写在 `drama.json` 里。像 DeepSeek Flash 这样的快模型也能照着范本稳稳出片；想加特殊定制画面时，也随时支持写自定义 JS 场景。
- **把常见翻车点提前拦在渲染前**：支持原稿逐字填充校验（不漏字不瞎改）、SeedAudio 1.5 脚本字数与语速体检、长字幕自动按标点拆成 1–2 行，渲染前还会自动抽帧检查有没有黑屏、场景漏挂载或断链图片。
- **零平台锁定、零第三方 HTTP 依赖**：兼容 Cola、Claude Code、Codex、Cursor 等任意遵循 Agent Skills 规范的客户端。

## 安装与配置

### 1. 安装本地依赖

需要 Python 3.9+、`ffmpeg` / `ffprobe`，以及本机装有 Chrome 或 Chromium：

```bash
git clone https://github.com/marswaveai/listenhub-audio-drama.git
cd listenhub-audio-drama
pip install Pillow numpy
```

把仓库放到你的 Agent skills 目录（或建立软链接）即可被自动识别。

### 2. 配置 ListenHub API Key（可选）

本仓库不包含任何密钥。如果要使用 ListenHub SeedAudio 1.5 API：

1. 登录你自己的 [ListenHub](https://listenhub.ai/) 账号，在设置页 **API Keys** 生成个人 Key。
2. 在本地终端配置环境变量（切勿提交到任何代码仓库）：

```bash
export LISTENHUB_API_KEY="lh_sk_your_personal_key_here"
```

如果本机之前配置过官方 ListenHub CLI，脚本也会自动读取 `~/.config/listenhub/openapi.json`。运行下面这句确认本地环境就绪：

```bash
python3 scripts/check_env.py
```

## 5 分钟跑通一支短片

仓库里附带了一份完整的 30 秒水墨皮影范本 [`examples/starter-ink-shadow/`](./examples/starter-ink-shadow/)，可以直接照着改：

```bash
# 1. 初始化工程（画风可选 copperplate / ink-shadow / papercut / storybook-cel / noir-manga / woodcut / oil-storybook）
python3 scripts/init_project.py init my-drama \
  --title "明朝那些事儿" \
  --subtitle "朱重八开局" \
  --style ink-shadow

# 2. 检查 SeedAudio 1.5 导演脚本（字数上限、时间轴、语速密度）
python3 scripts/script_builder.py lint-seedaudio examples/starter-ink-shadow/prompts/seedaudio-part1.txt

# 3. 用 ListenHub SeedAudio 1.5 一轨直出音频，并用云端转写对齐字幕
python3 scripts/listenhub_voice.py estimate --model listenhub-voice-1.5 --duration 32
python3 scripts/listenhub_voice.py generate \
  --text-file my-drama/prompts/seedaudio-part1.txt \
  --duration-hint 32 --out my-drama/audio/master.mp3
python3 scripts/listenhub_voice.py transcribe my-drama/audio/master.mp3 --out my-drama/tools/transcript.json
python3 scripts/align_audio.py \
  --audio my-drama/audio/master.mp3 \
  --script my-drama/prompts/part1.txt \
  --listenhub-transcript my-drama/tools/transcript.json \
  --output my-drama/tools/timing.json

# （如果不配 API Key、改用分句配音 + 背景音乐，可直接跑 mix_audio.py 自动混音并导出时间轴）
# python3 scripts/mix_audio.py --plan my-drama/tools/mix_plan.json --output my-drama/audio/master.m4a --timing my-drama/tools/timing.json

# 4. 生成分层图并本地抠图加纸偶描边（参考 examples/starter-ink-shadow/tools/prep.json）
python3 scripts/prep_assets.py my-drama/tools/prep.json --out-dir my-drama/assets/img
python3 scripts/prep_assets.py --preview my-drama/assets/img/pose_*.png --preview-out my-drama/review/alpha-check.png

# 5. 填好 drama.json → 同步舞台数据 → 量尺寸审位 → 浏览器实时预览 → 等你点头 → 渲染 1080p30 MP4
python3 scripts/init_project.py sync my-drama

# 审位：量一个门 / 床 / 帐杆的真实高度，换算出人物该多大、脚该踩在哪一行
python3 scripts/stage_audit.py measure --plate my-drama/assets/img/bg_room.png \
  --landmark 640,300,880,1010 --object-height 2.1
# 审位检查 + 每场渲染一帧带 100px 网格的对照表，用眼睛看比例对不对
python3 scripts/stage_audit.py audit --project my-drama

# 实时预览：整片在浏览器里按真实时间播放，顶部有场景条可以直接跳
python3 scripts/preview_stage.py --project my-drama
# 要录屏就用干净模式：藏掉控制条，点画面 / 空格播放，←/→ 逐帧推进
python3 scripts/preview_stage.py --project my-drama --hud off

# 你看完点头了才签收，签收之前渲染会直接拒绝
python3 scripts/preview_stage.py --project my-drama --approve --note "用户已看过"

python3 scripts/render_video.py --project my-drama --snapshot-at 0,5,18 --snapshot-dir my-drama/review
python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,20
python3 scripts/render_video.py \
  --project my-drama \
  --audio my-drama/audio/master.mp3 \
  --output my-drama/output-1080p.mp4 \
  --fps 30
```

渲染前必须先预览、由真人确认。`render_video.py` 没有 `tools/preview-signoff.json` 会拒绝编码；签收之后只要 `drama.json`、`timing.json` 或舞台数据再改一个字，签收作废，得重新预览。

渲染默认按 CPU 核数自动开多个 worker 并发抓帧再无损拼接，比单进程快四到五倍；也可以用 `--workers 1` 强制单进程。

成片里只有字幕。角色名标签、导演提示、音效卡默认全部关闭——那些是制作脚手架，不是给观众看的；确实需要时在 `drama.json` 里显式打开 `showRoleChip` / `showDirection` / `showCues` / `showCards`。

## 目录结构

```text
listenhub-audio-drama/
├── SKILL.md                      # Agent Skill 入口说明
├── README.md / README.en.md      # 中英文文档
├── LICENSE                       # MIT 协议
├── docs/demo-ming-preview.jpg    # 《明朝那些事儿》样片预览封面
├── examples/starter-ink-shadow/  # 30 秒完整范本工程（剧本、抠图配置、舞台配置）
├── assets/                       # 7 套画风配置 + 舞台引擎 + HTML 舞台模板
├── references/                   # ListenHub API、SeedAudio 提示词、分层美术、动效与画风指南
├── scripts/
│   ├── listenhub_client.py       # 零依赖 ListenHub OpenAPI 客户端
│   ├── listenhub_voice.py        # SeedAudio 1.5 生成 / 视频配音 / 翻配 / 分轨 / 云端转写
│   ├── listenhub_image.py        # Seedream 5.5 分层生图（支持本地定妆图参考）
│   ├── script_builder.py         # 原稿逐字校验、SeedAudio 脚本体检、长字幕自动切句
│   ├── align_audio.py            # ListenHub 云端转写 → Whisper → 声波包络三级对齐
│   ├── mix_audio.py              # 分句配音与 BGM 自动侧链压低混音
│   ├── prep_assets.py            # 抠图、孔洞清理、纸偶描边投影与棋盘格预览
│   ├── init_project.py           # 工程初始化与舞台数据同步
│   ├── preview_stage.py          # 本地起服务实时预览舞台（场景跳转 / 无控制条录屏 / 预览签收）
│   ├── stage_audit.py            # 人物比例与落地审位（量尺换算法 + 网格对照表）
│   ├── render_video.py           # Chrome CDP + FFmpeg 多进程并发渲染（含黑屏/断图/字幕守卫）
│   └── check_env.py              # 本地环境与路由体检
└── tests/
    └── test_pipeline.py          # 端到端自动化测试与密钥零泄露审计
```

## 运行测试

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — 见 [LICENSE](./LICENSE)。
