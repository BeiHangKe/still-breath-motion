# MV 制作工作流 · 技能包

从静帧素材到完整带字幕 MV 成片的工作流：**选帧定稿 → 语义排镜 → 歌词时间轴编辑 → 静帧呼吸感动效 → 全曲合片**。根目录的 `SKILL.md` 就是技能入口；其中「静帧呼吸感动效」是环节③，完整技术规范在 `modules/breath-motion/SKILL.md`，也可单独用于任意静帧动效。

> **为什么文件夹 / 仓库还叫 `still-breath-motion`？** 这是历史仓库名（来自早期版本的单帧动效技能），保留它是为了不破坏已经绑定该仓库的 AI 平台和本地安装路径；技能本身的显示名与顶层定位已是「MV 制作工作流」。

## 三种使用方式

1. **任意 AI 平台**：把本目录（不含 `.git`）打包成 zip 上传为技能；对话中说「用 MV 制作工作流技能」「继续做《水泥季节》MV」「重渲全曲」或「给静帧加呼吸感动效」即可触发。
2. **WorkBuddy / CodeBuddy 全局安装**：
   ```bash
   python3 mv_sync.py install     # → ~/.codebuddy/skills/still-breath-motion
   ```
   新开对话自动加载；更新时重跑 `install`。
3. **直接命令行**：
   ```bash
   python3 run_mv.py locate       # 定位项目目录（设置 MV_PROJECT 可指定）
   python3 run_mv.py layers       # 构建 L0/L1/L2/L3 互斥分层
   python3 run_mv.py qa           # 全帧质检
   python3 run_mv.py full         # 全曲合片
   python3 run_mv.py editor       # 生成手机端歌词时间轴编辑器 HTML
   ```

## 版本亮点（v6，2026-12-29 升级）

相比早期仅支持 v3 单帧 sprite 的版本，本次升级带来：

- **互斥分层**（`build_layers.py` + `breath_scene4.py`）：L1 人物与 L2 元素零重叠、背景零视差、误含人脸元素自动剔除，根治头像拉伸与墙板滑动；
- **全帧质检**（`qa_layers.py`）：40 帧自动检查互斥 / 静态重建误差 / 头脸保护区 / 视差，验收 `pass=40, warn=0, fail=0`；
- **全曲合片**（`render_full.py`）：720×1280 分层渲染 → 0.32s 叠化 → 1080×1920 + 三行双语字幕 + 母带，输出全曲与副歌短版；
- **手机端歌词时间轴编辑器**（`make_mobile_timeline.py`）：自包含单文件（内嵌 MP3 + 波形 + 缩略图 + 歌词），刻度定位、空白平移、金色接缝、标点优先级拆分、多选合并、复制、撤销重做；
- **完整避坑与 UX 规范**（`references/pitfalls.md`、`references/workflow.md`、`references/lyrics_editor.md`）。

## 素材说明

本技能包**只含代码、规范、锚点与小尺寸快照（约 300KB）**，不含静帧、母带、分层 PNG 和成片等大二进制。运行项目时把素材放在 `MV_PROJECT` 指向的工作目录；《水泥季节》的工程文本可通过 `mv_sync.py pull-project` 从 `BeiHangKe/mv-stills` 同步，二进制走原始交接包或压缩包。

## 环境依赖

Python 3.10+：`pip install opencv-python numpy pillow scipy scikit-image transformers torch imageio-ffmpeg`，另需 `ffmpeg`。SAM2 权重 `facebook/sam2.1-hiera-tiny` 首次自动下载（CPU 即可）。
