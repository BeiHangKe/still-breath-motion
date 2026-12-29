---
name: MV 制作工作流
description: 从静帧素材到完整成片的 MV 制作完整工作流：选帧定稿与风格统一、按歌词语义排镜、手机端歌词时间轴编辑器（波形/刻度定位/标点优先级拆分/多选合并/复制/撤销重做）、静帧呼吸感动效（L0–L3 互斥分层、零畸变镜头、光斑光束浮尘、全帧质检）、三行双语字幕与全曲合片。含《水泥季节 / Concrete Season》完整实战案例与全部可执行脚本。触发词：MV、做 MV、MV 制作、歌词字幕编辑器、歌词时间轴、静帧呼吸感、呼吸感动效、分层动画、重渲全曲、水泥季节、Concrete Season。
---

# MV 制作工作流

一套从**静帧素材**到**带双语字幕的完整 MV 成片**的可执行工作流，由《水泥季节 / Concrete Season》（40 帧、179.84s、1080×1920）实战打磨而成。

**范围关系**：本技能顶层是「MV 制作」，包含五个环节；「静帧呼吸感动效」是其中的**环节③**，详细技术规范见 [`modules/breath-motion/SKILL.md`](modules/breath-motion/SKILL.md)，它也可以单独拆出来给任意插画 / 海报 / 分镜加动效。

## 五个环节一览

| 环节 | 做什么 | 主要工具 / 文档 |
|---|---|---|
| ① 素材与风格 | 选帧定稿、重画替换、统一画风与人物一致性；输出逐帧对比展示页 | `最终版展示.html`、`references/workflow.md` §1 |
| ② 镜头语义排程 | 按歌词含义把静帧排到对应时间点（如 teacher → 教室、board up windows → 钉木板），定叠化与缩放 | `handoff/audio/shots.json`、`references/workflow.md` §2 |
| ③ 静帧呼吸感动效 | 逐帧盘点可动元素、L0–L3 互斥分层、整幅相似变换与随音乐呼吸镜头、原图元素刚体微动、**场景内部分层自发光**（随节拍明暗）、浮尘与全帧质检 | [`modules/breath-motion/SKILL.md`](modules/breath-motion/SKILL.md)、[`references/element_audit.md`](references/element_audit.md)、`run_mv.py layers/qa/check` |
| ④ 歌词时间轴与字幕 | 生成手机端自包含 HTML 编辑器，波形 + 刻度定位 + 标点优先级拆分 / 多选合并 / 复制 / 撤销重做，导出最终 JSON | `make_mobile_timeline.py`、`references/lyrics_editor.md` |
| ⑤ 全曲合片与质检 | 分层序列 → 0.32s 叠化 → 1080×1920 + 三行双语字幕 + 母带，输出全曲与副歌短版 | `render_full.py`、`run_mv.py full` |

## 何时使用

- 从零或接力制作一支 MV：选图、排镜、做动效、校准歌词、合成全曲；
- 已有 MV 项目，只想重做其中一环（例如「重新校准歌词时间轴」「按新 JSON 重渲全曲」「重做分层」）；
- 给单张插画 / 分镜 / 海报加零畸变呼吸感动效（直接用环节③）；
- 排查「头像拉伸变形」「木板或墙面滑动」「头发不该动却动了」「歌词太长要拆两条」「手机编辑器不好操作」。

## 快速开始

```bash
python3 run_mv.py locate       # 定位项目目录（或设 MV_PROJECT）
python3 run_mv.py layers       # 环节③：构建 L0/L1/L2/L3 互斥分层（可加 --frames F03）
python3 run_mv.py qa           # 环节③：全 40 帧质检 → layers/qa_report.json
python3 run_mv.py check        # 环节③：渲染前场景自检
python3 run_mv.py editor       # 环节④：生成手机端歌词时间轴编辑器.html
python3 run_mv.py full         # 环节⑤：分层渲染 + 叠化 + 三行双语字幕 + 母带 → 全曲 / 短版
```

项目定位顺序：`MV_PROJECT` 环境变量 → 当前目录及一级子目录 → `/workspace/concrete-season`。`run_mv.py` 会先把技能里的最新脚本同步到项目目录再执行，所以**改技能即改行为**。

## 环节要点

### ① 素材与风格
- 只替换用户明确指定的帧，其余一律用原图；不做未经确认的批量风格化（曾批量转换 31 帧后被用户反悔还原）。
- 跨帧露脸镜头锁定同一套五官与人物设定：20 岁上下、清瘦匀称、非亚裔轮廓、深棕中长微卷发，深色短夹克 + 浅色素 T + 修身深色长裤 + 白球鞋。
- 画风是参数预设（剪纸 / 扁平几何 / 水彩等），不是技能边界。

### ② 镜头语义排程
- `shots.json` 的顺序必须跟歌词语义匹配，不是简单按帧号排；开头第二张图不得重复出现。
- 结尾帧按用户要求定为夜晚繁华街道（F39/F40 已对调）。
- 镜头变化（推拉、叠化）留给合片阶段按音乐和歌词设计。

### ③ 静帧呼吸感动效
完整规则见 [`modules/breath-motion/SKILL.md`](modules/breath-motion/SKILL.md) 与 [`references/element_audit.md`](references/element_audit.md)（逐帧盘点清单）。**必须先逐张看完全部静帧、登记所有真实存在的可动要素（鸟、纸、落叶、树叶、藤蔓、户外头发、云、窗帘、灯笼、雨滴、涟漪、车流、光束），再决定做不做**；禁止用户点到哪一帧才补哪一帧。核心四条：
1. **互斥分层**：`L0_background` / `L1_subject`（严格静止）/ `L2_motion_<name>`（原图真实存在的可动元素）/ `L3_light`，**L1 与 L2 零重叠**，`BG_PARALLAX = 0`；
2. **整幅相似变换镜头**：缩放 + 平移同一矩阵作用于全画面，直线永远直；
3. **元素刚体微动**：先抠出、擦净原位，再等比贴回；室内/车内头发衣摆不动，户外才给头发/树叶/纸张/悬空下垂腿 0.8–1.1° 长周期错相微摆；
4. **场景内光影与质检**：先用 `build_lights.py` 提取真实发光核与受人物遮挡的光晕，按节拍错相呼吸自发光，再叠加弱光斑、体积光束、三层浮尘与锁定屏幕坐标的纸纹；`qa_layers.py` 逐帧验收，有 FAIL 不渲染（`pass=40, warn=0, fail=0`），并目视全 L2 叠加图确认无墙体/人脸误动。

### ④ 歌词时间轴与字幕
- 编辑器是**自包含单文件 HTML**（内嵌 MP3、波形峰值、歌词数据），手机可直接打开、离线可用；默认使用 `data/rows_final.json` 的 77 行校准歌词。
- 设计规格与用户锁定偏好见 `references/lyrics_editor.md`：顶栏时间 / 模式 / 复制 JSON 固定布局；刻度条定位播放头、空白处左右滑平移视野；金色接缝改两句分界；三行模式禁重叠、单行可覆盖加轨。
- 外置常驻按钮：**拆分**（按 句号→叹号→问号→破折号→省略号→分号→逗号→顿号 优先级，直接替换原句，按字数分配时间，英文同步切）、**合并**（仅相邻块可选，点 ✓ 完成）、**复制**（复制完全一致的一条接在后边）、**↶ 撤销 / ↷ 重做**（最多 80 步）。
- 编辑卡只保留「从头听 / i←当前 / o←当前 / 切开 / 删除本行」，不要「＋ 新行」（曾因空间判断逻辑被用户要求删除）。

### ⑤ 全曲合片
- 720×1280 分层渲染 → 0.32s 叠化 → 升 1080×1920 + 三行双语字幕 + 母带，输出 `水泥季节_ConcreteSeason_全曲.mp4` 与 `副歌短版.mp4`。
- 片尾只写歌名 + 译文 + 署名「北杭 / Maxwell」，**不出现「制作人」三字**；封面基准帧 F09，不另出封面。
- 改了 `rows.json` 就必须重渲全曲与短版，现存 MP4 若基于旧字幕则视为过期。

## 红线（绝不违反）

- **不用逐像素深度 remap / 位移场**：同色面内位移不均必然拉弯硬边、让远处建筑群起波纹；镜头只做整幅相似变换。
- **分层严格互斥**，sprite 加载时再次扣除人物区；背景绝不视差滑动。
- **不新增原图没有的元素**：车、鸟、人、云、光斑都必须在原图里先定位到，再「抠出 → 擦除 → 贴回」。
- **元素只做统一相似变换下的刚体运动**，禁止拉伸压缩；SAM 框误含人脸（重叠率 >45%）自动剔除。换 SAM3 不能根治分层问题，根因是重叠与视差。
- **室内无风不动头发衣摆**；户外微摆要长周期、小角度、错相。
- **局部提亮，不整帧压暗**；光斑光束浮尘只在原图已有光源处呼吸。
- **坐标必须实测**：放大加网格量像素；改锚点或重建分层后**必须跑 `qa`**，有 FAIL 不渲染。

## 文件地图

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 顶层入口：MV 制作工作流（本文件） |
| `modules/breath-motion/SKILL.md` | 环节③「静帧呼吸感动效」完整技术规范（可独立使用） |
| `run_mv.py` | ★ 统一入口：locate / sync / layers / qa / check / full / editor / anchor |
| `mv_sync.py` | 安装到全局技能目录 + GitHub 同步技能与工程文本 |
| `build_layers.py` / `build_lights.py` / `breath_scene4.py` / `render_full.py` / `qa_layers.py` | 环节③⑤：互斥分层与蒙版清洗、场景内自发光源、分层渲染引擎、全曲合片、全帧质检 |
| `references/element_audit.md` | ★ 全 40 帧可动元素盘点清单与「先盘点后分层」流程 |
| `breath_scene2.py` / `check_scene.py` / `breath_pipeline.py` | v3 快速样片管线、渲染前自检、公共工具 |
| `make_mobile_timeline.py` | 环节④：手机歌词时间轴编辑器生成器 |
| `references/workflow.md` | 完整工作流、工程布局、用户锁定偏好 |
| `references/lyrics_editor.md` | 环节④：编辑器 UX 设计规格与数据契约 |
| `references/pitfalls.md` | 已修 bug 与预防清单（畸变 / 滑动 / SAM3 结论 / 手机 UX） |
| `references/element_audit.md` | ★ 逐帧可动元素盘点流程与 40 帧登记清单（含 SAM variant 筛选、叠加验收） |
| `references/breath_spec.md` / `references/method.md` / `references/legacy_handoff.md` | 动效规范、通用方法论、早期交接记录 |
| `presets/concrete-season/` | 《水泥季节》最终案例（40 帧锚点 / 40 镜排程 / 77 行歌词 / 节拍特征） |
| `data/` | 最终歌词与镜头排程快照，保证空环境也能重建编辑器 |
| `project_state.json` | 最近一次同步的工程状态快照 |

## 内置案例、安装与同步

**《水泥季节 / Concrete Season》**：40 帧扁平剪纸风竖屏 MV（179.84s，1080×1920/30fps，BPM 86.54）。最终状态：16 张重画 + 24 张原图、F39/F40 对调、分层 v6 质检 `pass=40, warn=0, fail=0`、77 行校准歌词。复现时把交接包解压到项目目录，设 `MV_PROJECT` 指向它；案例参数在 `presets/concrete-season/`，新项目复制为 `presets/<你的项目>/` 后按实际画面实测替换，**不要照抄坐标**。

- **上传到其他 AI**：把本目录（不含 `.git`）打包为 zip，根 `SKILL.md` 即技能入口。
- **WorkBuddy / CodeBuddy 安装**：`python3 mv_sync.py install` → `~/.codebuddy/skills/still-breath-motion`（目录名沿用历史仓库名以保证已绑定兼容，技能显示名是「MV 制作工作流」）。
- **GitHub 同步**：技能源 `BeiHangKe/still-breath-motion`；工程文本源 `BeiHangKe/mv-stills`。对话里说「从 GitHub 同步技能」即执行 `mv_sync.py pull-skill`；更新后 `push-skill` 推送并重新打包 zip。大二进制（静帧 / 母带 / layers / 成片）不入库，走项目目录或压缩包。

环境依赖：Python 3.10+，`opencv-python numpy pillow scipy scikit-image transformers torch imageio-ffmpeg` + `ffmpeg`；SAM2 权重 `facebook/sam2.1-hiera-tiny`（CPU 即可，首次自动下载，掩码缓存在 `.breath_cache/`）。
