# 万物皆弧 · 4K 60fps 卡点大片 Agent Skill (`arc-matchcut-video`)

一套让 **DeepSeek / 豆包 Harness、TRAE、Claude Code、OpenCode、Antigravity** 等任意支持执行本地命令的 AI Agent，手把手带你复刻「万物皆弧」城市/品牌 4K 60fps 卡点大片的完整技能包。

## 目录结构

```text
arc-matchcut-video/                # 目录名取 SKILL.md frontmatter 里的 name
├── SKILL.md                       # Agent 核心技能说明（放入对应 Agent 的 skills 目录即可激活）
├── README.md                      # 给人类看的快速上手说明
├── templates/
│   └── shots.example.json         # 分镜字段示例（6 镜，含明暗文字、沿弧弯曲、offsetY 校准字段）
└── scripts/
    ├── 01_init_project.py         # 生成圆弧模板和红线图，按实际音乐检测节拍
    ├── 02_qa_contact_sheet.py     # 红线圆弧对齐质检拼图（加 --apply-offset 出成片真实对齐验收图）
    └── 03_render_video.mjs        # 无头 Chrome 渲染透明沿弧字幕 + FFmpeg 一键合成 1080p60/4K60
```

## 怎么安装到你的 Agent 里？

- **TRAE / Claude Code / OpenCode / Antigravity**：把整个 `arc-matchcut-video-skill` 文件夹复制到你的 `.agents/skills/` 或 `.claude/skills/` 目录下，重启对话。
- **DeepSeek / 豆包 Harness（或其他本地 Coding Agent）**：直接把 `SKILL.md` 的路径告诉 Agent，说一句：
  > 「请阅读 `arc-matchcut-video-skill/SKILL.md`，按照里面的流程一步一步带我制作一个【西安/杭州/北京/我的家乡】的万物皆弧 4K 卡点视频。」

## 环境前置要求（均免费开源）

- **Python 3.12**（推荐）。音乐分析使用 [librosa](https://github.com/librosa/librosa)，可在独立环境安装 `librosa==0.11.0`，也可用以下命令直接运行。

```bash
uv run --python 3.12 --script scripts/01_init_project.py --project ./demo --bgm "音乐.wav"
```

uv 按脚本声明自动管理依赖，首次需联网。默认开场至少 0.6 秒。加 `--ref-video "参考.mp4"` 可将参考片切镜节奏对齐音乐拍点，仅音乐时根据响度和重音选拍。已有音频或切点时默认拒绝重跑，建议另建项目。确认重排后才使用 `--overwrite`，旧音频和卡点自动备份到 `assets/audio/backup-*/`。

开工前可提供参考模板。独立音乐优先于参考片原声，按试听复核后的切点决定镜数。无音乐的新项目只生成模板。旧版按画面检测的 `--scene-threshold` 已移除。
- **Node.js 18+**（零 npm 依赖，直接 `node` 运行）
- **FFmpeg**（macOS: `brew install ffmpeg` / Windows: `winget install Gyan.FFmpeg`）
- **Google Chrome 或 Microsoft Edge**（用于无头渲染高精透明沿弧中英文字幕）
