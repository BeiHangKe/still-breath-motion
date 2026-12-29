---
name: 静帧呼吸感动效（MV 动效子模块）
description: MV 制作工作流的环节③子模块，也可独立使用：把静态插画、海报、绘本、分镜或 MV 静帧变成零畸变、有局部生命感的视频。互斥分层（L0 背景 / L1 人物 / L2 可动元素 / L3 光效）、整幅相似变换镜头、原图元素刚体微动、光斑光束浮尘呼吸、全 40 帧质检。适配剪纸、扁平、水彩等风格，支持竖版横版，可配音乐也可无音频独立渲染。触发词：静帧呼吸感、呼吸感动效、分层动画、防头像畸变、墙面滑动。
---

# 静帧呼吸感动效（MV 制作工作流 · 环节③子模块）

> 本文件是顶层 `../SKILL.md`（MV 制作工作流）中「③ 静帧呼吸感动效」环节的完整技术说明，也可单独用于非 MV 的插画 / 海报 / 分镜动效。
>
把一张静态插画「 gently 唤醒」成镜头，同时**完全不破坏原图构图**：不生成新物体、不改画风、不拉弯硬边、不让静止结构滑动。

核心由四层构成（v6 互斥分层方案，经过《水泥季节》40 帧全曲实战验证）：

1. **互斥分层**：`L0_background`（干净背景）/ `L1_subject`（人物主体，严格静止）/ `L2_motion_<name>`（原图真实存在的可动元素 sprite）/ `L3_light`（光源高光）。**L1 与 L2 零重叠**，背景 `BG_PARALLAX = 0`。
2. **整幅相似变换镜头**：缩放 + 平移用同一个矩阵作用于全画面，可叠音乐鼓点脉冲；直线永远直，零畸变。
3. **原图元素刚体运动**：先抠出、擦净原位、再以刚体平移 / 绕固定端小角度旋转 / 等比缩放贴回新位；统一相似变换，禁止拉伸压缩。
4. **场景内分层自发光 + 自动化质检**：`build_lights.py` 提取发光核与受人物遮挡的光晕，随音乐节拍错相呼吸；辅以弱光斑、体积光束、三层浮尘、锁定屏幕坐标的纸纹；`qa_layers.py` 逐帧检查互斥、重建误差、头脸保护区与零视差，并目视全 L2 叠加图确认无墙/脸误动。

风格（剪纸、扁平几何、水彩、厚涂、像素等）**只是参数预设**：决定抠像规则、光带强度、纸纹与运动幅度。《水泥季节》是内置完整案例，不是本技能的边界。

## 何时使用

- 给插画 / 分镜 / 海报 / MV 静帧加「呼吸感」局部动画，输出单帧样片或全曲视频；
- 需要真正分层（人物、元素、光效各层独立）并防止头像畸变 / 木板或墙面滑动；
- 批量渲染帧序列、做全 40 帧质检，或合成为带音频与三行双语字幕的完整 MV；
- 校准歌词字幕时间轴：生成手机端自包含 HTML 编辑器，波形 + 刻度定位 + 拆分/合并/复制/撤销重做；
- 排查「建筑拉弯 / 元素脱轨 / 穿模 / 没动 / 抠像脏边 / 分层错位 / 字体遮挡」。

## 快速开始

### 1. 无音乐、无分层，单张图先跑通（v3 快速样片）

新建 `anchors.json`，只写镜头与氛围（不写元素就绝不会凭空生成任何东西）：

```json
{"camera": {"z0": 1.0, "z1": 1.06, "beat_amp": 0.0},
 "grain": 1.0, "horizon_glow": {"y": 0.42, "strength": 0.08}}
```

```bash
python3 breath_scene2.py --still your.png --anchors anchors.json --out preview.mp4 --dur 5
python3 check_scene.py --stills . --anchors anchors.json --frames your
```

### 2. 配音乐节拍

`shots.json` 提供镜头排程（`p`、`t0/t1`、`z`、`c`），`features.json` 提供 `beat_times / rms / bpm / bin_seconds`：

```bash
python3 breath_scene2.py --still your.png --anchors anchors.json \
  --shots shots.json --features features.json --out preview.mp4 --dur 5
```

### 3. 互斥分层 + 质检 + 全曲合片（推荐主流程）

```bash
# 统一入口：自动定位项目目录、同步技能脚本到项目、执行
python3 run_mv.py locate                # 确认项目目录（或设 MV_PROJECT）
python3 run_mv.py layers                # 构建 L0/L1/L2/L3 互斥分层（可加 --frames F03）
python3 build_lights.py                 # 场景内部分层自发光源（L3_self_core/halo + light_sources.json）
python3 run_mv.py qa                    # 全 40 帧质检 → layers/qa_report.json
python3 run_mv.py check                 # 渲染前场景自检（可加 --frames F03）
python3 run_mv.py full                  # 分层渲染 + 叠化 + 三行双语字幕 + 母带 → 全曲/短版
python3 run_mv.py editor                # 生成手机端歌词时间轴编辑器.html
```

项目定位顺序：`MV_PROJECT` 环境变量 → 当前目录及一级子目录 → `/workspace/concrete-season`。标准布局见 `references/workflow.md` 第二节。

### 4. 跨 AI / 跨设备安装

- **上传技能包**：把本目录打包为 zip（不含 `.git`），在目标 AI 平台上传为技能即可；核心入口就是根目录的 `SKILL.md`。
- **WorkBuddy / CodeBuddy 环境一键安装**：
  ```bash
  python3 mv_sync.py install     # 安装到 ~/.codebuddy/skills/still-breath-motion
  ```
  同一环境的所有新对话自动加载；更新只需重跑 `install` 或替换该目录。
- **工程文本同步**：`mv_sync.py push-project / pull-project` 与 `BeiHangKe/mv-stills` 同步脚本、锚点、rows/shots（大二进制静帧/音频/成片不入库，走压缩包或 Release）。

## 红线（绝不违反）

- **不用逐像素深度 remap / 位移场**：同色面内位移不均必然拉弯硬边、让远处建筑群起波纹；镜头只做整幅相似变换。
- **分层严格互斥**：`L1` 与 `L2` 零重叠，sprite 加载时再次扣除人物区；`BG_PARALLAX = 0`，背景绝不视差滑动。
- **不新增原图没有的元素**：车、鸟、人、云、光斑都必须在原图里先定位到，再「抠出 → 擦除 → 贴回」。
- **元素只做统一相似变换下的刚体运动**：整只平移 / 绕固定端小角度旋转 / 等比缩放，禁止拉伸压缩；SAM 框误含人脸（重叠率 >45%）自动剔除。
- **室内/车内无风：头发、衣摆一律不动**；户外才给头发/树叶/纸张/悬空下垂腿微摆（0.8–1.1°、长周期、错相）。
- **局部提亮，不整帧压暗**：光斑/光束/浮尘在原图已有光源处呼吸，纸纹锁定屏幕坐标。
- **坐标必须实测**：放大加网格量像素；改锚点或重建分层后**必须跑 `qa`**，有 FAIL 不渲染。

## 文件地图

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 技能入口（本文件） |
| `run_mv.py` | ★ 统一入口：locate / sync / layers / qa / check / full / editor / anchor |
| `mv_sync.py` | 安装到全局技能目录 + 工程文本 GitHub 同步 |
| `build_layers.py` | ★ 互斥分层构建：L0/L1/L2/L3 + `layer_manifest.json`，自动剔除误含人脸的元素 |
| `breath_scene4.py` | ★ 分层驱动渲染引擎 v6（背景零视差、光效/浮尘独立运动） |
| `render_full.py` | ★ 全曲合片：40 镜头 + 0.32s 叠化 + 三行双语字幕 + 母带 + 副歌短版 |
| `qa_layers.py` | ★ 全 40 帧质检（互斥 / 静态重建误差 / 头脸保护区 / 背景视差） |
| `breath_scene2.py` | v3 单帧快速管线（sprite + 节拍镜头），适合无分层样片与通用静帧 |
| `check_scene.py` | 渲染前自检：抠像健康度、擦除波及、出画、车道约束、镜头缩放 |
| `breath_pipeline.py` | 公共工具（ffmpeg 探测、缓存、绘制原语） |
| `make_mobile_timeline.py` | 手机端歌词时间轴编辑器生成器（自包含单文件 HTML） |
| `references/method.md` | 通用方法论、v3 锚点字段、运动配方库与自检清单 |
| `references/workflow.md` | 完整七步工作流、工程布局、用户锁定偏好 |
| `references/lyrics_editor.md` | 手机歌词编辑器设计规格与数据契约 |
| `references/pitfalls.md` | 已修 bug 与预防清单（畸变/滑动/SAM3 结论/手机 UX） |
| `references/breath_spec.md` | 原版呼吸感动效详细规范 |
| `presets/concrete-season/` | 《水泥季节》最终案例（40 帧锚点 / 40 镜排程 / 77 行歌词 / 节拍特征） |
| `data/` | 最终歌词与镜头排程快照，保证空环境也能重建编辑器 |
| `project_state.json` | 最近一次同步的工程状态快照 |

## 内置案例：《水泥季节 / Concrete Season》

40 帧扁平剪纸风竖屏 MV（179.84s，1080×1920/30fps，BPM 86.54，署名「北杭 / Maxwell」）。最终状态：16 张重画 + 24 张原图、F39/F40 对调以夜晚繁华街道收尾、分层 v6 质检 `pass=40, warn=0, fail=0`、77 行校准歌词、全曲与副歌短版已合成。

复现或继续迭代时，把交接包解压到项目目录（如 `/workspace/concrete-season`），设置 `MV_PROJECT` 指向它，然后直接运行 `run_mv.py`。案例参数在 `presets/concrete-season/`；新项目复制该目录为 `presets/<你的项目>/`，按目标风格实测替换抠像与光带参数，**不要照抄坐标**。

环境依赖：Python 3.10+，`opencv-python numpy pillow scipy scikit-image transformers torch imageio-ffmpeg` + `ffmpeg`；SAM2 权重 `facebook/sam2.1-hiera-tiny`（CPU 即可，首次自动下载，掩码缓存在 `.breath_cache/`）。
