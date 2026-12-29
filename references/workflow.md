# 完整工作流与用户锁定偏好

> 本文件是 `SKILL.md` 的展开版：记录从交接包/压缩包到成片的每一步，以及对话中用户反复确认过的偏好。新开对话时先读本文件再动手。

## 0. 项目基本信息

| 项 | 值 |
|---|---|
| 歌名 | 水泥季节 / Concrete Season |
| 署名 | 北杭 / Maxwell（片尾只写歌名+译文+署名，**不出现"制作人"三字**） |
| 时长 / 帧率 / 画幅 | 179.84s（2:59），BPM 86.54，30fps，1080×1920（9:16 竖屏） |
| 人声与字幕 | 英文说唱底子 + 中英双语字幕，三行滚动 |
| 画风 | 扁平几何拼贴 / 剪纸风（硬边色块、纸纹颗粒、分层拼贴），非写实、非厚涂、非 3D |
| 人物锚点 | 20 岁上下、清瘦匀称、非亚裔轮廓、深棕中长微卷发；深色短夹克 + 浅色素 T + 修身深色长裤 + 白球鞋 |
| 封面基准帧 | F09（街角路灯背影，上三分之一留标题位），不另出封面 |
| 露脸帧 | F06、F12、F15、F19、F24、F28、F29、F33、F35（跨帧锁五官） |
| 仓库 | `BeiHangKe/mv-stills`（main；PAT 经典 token 仅勾 `repo`，网址 https://github.com/settings/tokens） |

## 1. 素材来源与选帧定稿

1. 原始交接包 `水泥季节_完整交接包.zip` 解压后即工程根；GitHub 仓库提供文本工程 (`concrete-season/`、`_shared/elements/`)。二进制静帧与母带走压缩包或 Release。
2. 用户回传 `关键帧重画16张.zip`：仅替换 16 张重画，**其余 24 张一律用原图**，不做批量风格化（曾试过 `stylize_papercut.py` 批量转 31 帧，用户反悔已还原）。
3. 用 `最终版展示.html` 逐帧比对筛选（40 帧大图 + 筛选 + 替换前后对照）；用户要求**最后两帧对调**：夜晚繁华街道放 F40 收尾。
4. 定稿后更新 `handoff/assets/stills/` 和 `handoff/audio/shots.json`，不要在后续流程中再替换静帧。

## 2. 语义排镜（`handoff/audio/shots.json`）

- 40 镜的顺序按**歌词语义**匹配画面，不是简单顺序排列：`teacher` → 教室帧；`board up the windows` → 钉木板帧；`若你站在街角 / 灯火川流不息` → 街角夜景帧。
- 检查开头第二张图不要出现两次（曾经重复过）；镜头变化留给合片按音乐与歌词设计。
- 每镜字段 `k/p/t0/t1/z/c/fx/td`（帧号、时间、缩放、焦点、动效提示、叠化）。`fx` 只是旧渲染器提示，是否真有元素以静帧画面为准。

## 3. 锚点标注（`breath_anchors.json`）

顶层按 `F01…F40` 分 key，每帧含 `frame`、`music`、`light_spots[]`、`light_beams[]`、`motes`、`grain`、`seed`、`elements[]`。

用户明确的室内/户外规则：
- **室内 / 车内 / 无风场景**：头发、衣摆一律不动，只保留光斑、光束、浮尘呼吸。
- **户外场景**：头发自然微摆（多缕、0.8–1.1°、周期 3.6–4.1s、错相）；树叶、纸张、布幔、坐在高处下垂没有落点的腿轻微摆动。
- **片头无音乐前**：保持静止，不抖动。
- **光效**：双频光斑（缓慢漂移、可见）、体积光束、三层光尘，纸纹锁定屏幕坐标；禁止整帧压暗。

坐标必须放大加网格实测像素，禁止凭感觉。SAM2 抠像缓存于 `.breath_cache/masks/`，删缓存只变慢不改变结果。

## 4. 互斥分层（`build_layers.py` → `layers/Fxx/`）

v6 起的严格互斥方案（解决头像畸变与静止结构滑动）：

```
L0_background.png       干净背景（inpaint 掉人物与可动元素）
L1_subject.png          人物主体（严格静止）
L2_motion_<name>.png    可动元素 sprite（仅原图真实存在的元素）
L3_light.png            原图光源高光提取层
layer_manifest.json     分层清单与运动参数
```

核心代码约束：
- `L2` 扣除人物实心区：`sp['alpha'] = a * (~sm_solid).astype(np.float32)`
- `L1` 扣除元素区：`l1_alpha = sm_soft * (~l2_all).astype(np.float32)`
- 元素 mask 与人物区重叠率 > 45% **自动剔除**，并清理旧的 `L2_motion_*.png`
- 所有元素只做**统一相似变换**（等比缩放 + 平移），杜绝拉伸畸变
- `breath_scene4.py` 中 `BG_PARALLAX = 0`（背景零视差），`MOTION_GAIN=1.80`、`LIGHT_GAIN=1.65`、`DRIFT_GAIN=1.45`、`MOTE_GAIN=1.40`
- sprite 加载时运行时再次扣除人物区作为双保险

## 5. 全 40 帧质检（`qa_layers.py`）

每次改锚点或重建分层后运行，输出 `layers/qa_report.json`，检查：
1. L1/L2 互斥（零重叠）
2. 静态重建误差（背景/墙/木板不滑动）
3. 头脸保护区（不拉伸、不畸变）
4. 背景视差为零

有 FAIL 以非零码退出。验收目标：`pass=40, warn=0, fail=0`。

## 6. 歌词时间轴编辑器

设计规格与验收口径见 `references/lyrics_editor.md`。要点：
- 用户通过手机编辑并**复制 JSON 回传**，收到后写入 `handoff/audio/rows.json` 与本技能 `scripts/data/rows_final.json`，再重渲。
- 当前最终版为 **69 行**（2026-12-29 用户校准）。
- 编辑器生成命令 `python3 run_mv.py editor`，生成项目根下 `歌词时间轴编辑器.html`，自包含单文件。

## 7. 全曲合片（`render_full.py`）

流程：
1. 按 `shots.json` 用 `breath_scene4.py` 逐镜渲染 720×1280 分层片段（可复用已有 clip）
2. 0.32s 叠化转场，升采样 1080×1920
3. 叠加三行滚动双语字幕、片头标题卡（2.4–8.4s）、片尾署名卡（176.2–179.5s），字幕渲染器在 `handoff/renderer/lyrics.py`
4. 合入 `handoff/master.wav`，输出 `水泥季节_ConcreteSeason_全曲.mp4` 与 `水泥季节_ConcreteSeason_副歌短版.mp4`

导入路径注意：`render_full.py` 需要 `sys.path.insert(0, ROOT)` 和 `sys.path.insert(0, os.path.join(ROOT, 'handoff/renderer'))`，然后 `import breath_scene4, lyrics`、`from lib import FF, W, H, FPS`（曾经因缺路径报错，已修）。

## 8. 交付物清单

- `水泥季节_ConcreteSeason_全曲.mp4`（1080×1920 / 30fps / 179.84s）
- `水泥季节_ConcreteSeason_副歌短版.mp4`（约 33.5s）
- `最终版展示.html`（40 帧最终选图、大图与替换前后对照）
- `歌词时间轴编辑器.html`（手机端自包含编辑器）
- `layers/qa_report.json`（全 40 帧质检报告）
- 双语 SRT（`handoff/docs/水泥季节.srt`，如歌词有改动需同步重生成）

## 9. 用户偏好锁定清单（勿反复询问）

- 只要成品结果，能自己决定的就直接决定；不要重复解释模型技术细节（SAM/SAM3 结论已给过）。
- 室内头发不动、户外微摆；后半段也要有可见动效，不能只做开头。
- 必须真正分层，不能整图渲染糊弄。
- 手机编辑器：极简、主操作区尺寸固定不跳动、按钮不越界不误触、右手操作优先（播放键右下）、不显示画面只显示歌词、全曲跟随与撤销在编辑卡外置。
- 三行模式禁止相邻歌词块重叠（拖金色接缝改分界），单行模式允许覆盖加轨。
