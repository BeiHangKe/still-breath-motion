# 交接说明：换一个 AI 也能继续做完《水泥季节》MV

> 生成日期：2026-12-28 ｜ 工作目录：解压后的 `水泥季节/`
> 读完本文件 + `呼吸感动效流程.md`，就能接手继续渲染，不需要前序对话。

## 1. 一句话现状

40 张静帧、母带、镜头排程、字幕、旧渲染器都在 `handoff/`；**无畸变呼吸感管线 `breath_scene2.py` v3 已跑通，F01–F40 全 40 帧锚点齐备并通过 `check_scene.py` 全量自检**；**全曲 1080×1920 成片与副歌短版已由 `render_full.py` 合成**（三行双语字幕、0.32s 叠化、片头/片尾卡片、母带）。F01–F09 样片在 `samples/` 供单帧复核。

## 2. 这套方法是什么（以及为什么这样做）

代码渲染 = 一个“零自由度的剪纸动画师”：**没有 AI 生成、不改原图构图**，所以不会画风漂移。只做三件事：

1. **整幅相似变换镜头**（缩放 + 平移，同一矩阵作用全画面）→ 直线永远是直线，零畸变；
2. **原图元素精灵（sprite）刚体运动** → 先抠出、擦掉原位、再贴到新位；只动原图已有的东西；
3. **光/烟/浮尘/纸纹的呼吸** → 局部提亮、锁定屏幕坐标。

**红线（违反任何一条都会出现之前反复修过的 bug）：**

- 不要用逐像素深度 remap / 位移场做推拉——剪纸硬边必然被拉弯、远处建筑群必畸变（已全部废弃）。
- 不新增原图没有的元素（车、人、鸟、云都不许凭空加）。
- 元素必须整只平移 / 绕固定端刚体旋转 / 等比缩放，禁止拉伸压缩。
- 云的背后天空要先补干净，再让云作为独立 sprite 漂移（不要平移整条天空带）。
- 车辆只接替原图车辆，而且必须沿实测车道中线走，不能贴路缘；前方静止车不要接替。
- 车/烟/窗灯等坐标要实测（放大看像素），不要凭感觉写。

## 3. 文件地图

```
水泥季节/
├── SKILL.md                 # 技能入口（给 AI 读的简版）
├── NEXT_AI_HANDOFF.md       # 本文件
├── 呼吸感动效流程.md          # 完整规范：铁律 / 管线 / 锚点字段 / 坑清单 / 自检清单
├── breath_scene2.py         # ★ 主渲染管线 v3（sprite + 光束/三层光尘 + 段落镜头编排）
├── stylize_papercut.py      # ★ 扁平剪纸风统一：31 张非剪纸静帧保构图风格化\n├── 重画清单_非剪纸风格.md    # 40 帧风格分级与逐帧提示词（已由 stylize_papercut.py 批量处理）\n├── build_layers.py          # ★ 分层构建：40 帧拆成 L0 背景 / L1 人物 / L2 可动元素 / L3 光源
├── breath_scene4.py         # ★ 分层驱动渲染引擎 v4（各层独立运动，人物主体严格静止）
├── render_full.py           # ★ 全曲合片（40 镜头渲染 + 叠化 + 字幕 + 母带 + 副歌短版）
├── layers/                  # 40 帧独立 RGBA 图层（约 160MB，工作区交付，不入库）
├── breath_pipeline.py       # 旧版（提供公共工具 FF/CACHE/绘制原语；legacy 深度管线已停用）
├── check_scene.py           # 渲染前自检：抠像/擦除/位移/车道/镜头
├── breath_anchors.json      # 逐帧锚点（F01–F40 全齐）
├── samples/                 # 单帧样片 F01–F09（720×1280，5 秒）
├── 水泥季节_ConcreteSeason_全曲.mp4      # 1080×1920 全曲成片（179.84s）
├── 水泥季节_ConcreteSeason_副歌短版.mp4  # 副歌短版（33.48s）
└── handoff/                 # 原始资源包（不要改）
    ├── assets/stills/       # 40 张静帧 F01…F40（png/jpg 混用）
    ├── master.wav           # 母带（179.84s，BPM 86.54）
    ├── audio/shots.json     # 40 镜排程：t0/t1/z(缩放)/c(焦点)/fx/转场
    ├── audio/rows.json      # 36 条双语字幕排程
    ├── features.json        # beat_times / rms / bpm（镜头节拍脉冲用）
    ├── renderer/            # 旧渲染器（plates.py / lyrics.py / lib.py）
    ├── scripts/render_all.sh# 旧成片脚本（合片时参考）
    └── HANDOFF.md           # 初版交接文档（曲目/设定/歌词信息）
```

## 4. 环境依赖

需要 Python 3.10+。本机（原环境）版本：python 3.11、opencv 5.0、numpy 2.3、transformers 5.22、torch 2.15（CPU 即可）、Pillow、scikit-image、imageio-ffmpeg。

```bash
pip install opencv-python numpy pillow scikit-image transformers torch imageio-ffmpeg
# ffmpeg 会被自动探测：优先 imageio-ffmpeg 自带二进制，其次系统 ffmpeg
# SAM2 权重首次运行自动下载（约 150MB）：facebook/sam2.1-hiera-tiny
```

CPU 即可，单帧渲染约 10–20 秒（720×1280、5 秒、30fps）。首次跑某帧会调用 SAM2 抠像，缓存写入 `.breath_cache/masks/`；删缓存只会变慢，不会改变结果。

## 5. 三条命令

```bash
cd 水泥季节
python3 check_scene.py                                  # 全 40 帧自检（0=通过，1=有硬失败）
python3 build_layers.py                                 # 首次需构建分层 PNG（可缓存复用）
python3 render_full.py                                  # 一键全曲合片 + 副歌短版
python3 breath_scene2.py --still handoff/assets/stills/F03.jpg \
  --out samples/F03_呼吸感.mp4 --anchors breath_anchors.json --dur 5.0
# preview：加 --w 360 --h 640 快速看；正式建议 720×1280（全曲成片再上 1080×1920）
```

`--dur` 应取 `handoff/audio/shots.json` 中该帧 `t1-t0`（样本帧先统一 5 秒对齐评测；全曲成片用真实镜头时长）。

## 6. 逐帧标准作业流程（SOP）

每帧重复以下 7 步，**不要跳步骤**：

1. **读镜头信息**：`handoff/audio/shots.json` 找 `p=="Fxx"`，记 `t0/t1/z/c/fx`。
2. **看静帧**：放大逐块扫一遍，列出**原图真实存在**的可动元素：云、鸟、布幔、灌木/植物、头发、车辆、烟、窗、光斑、浮尘、落叶、水波……（没有就不写）
3. **量像素坐标**：用带坐标网格的放大图量 `box_px`（像素坐标，不是归一化）。云还要判断是亮白云（`cloud_rule` 默认 `bright`）还是蓝灰剪影云（`cloud_rule: "dark"`，F01 那种）。
4. **写锚点**：往 `breath_anchors.json` 里加 `Fxx` 节点（字段见 `呼吸感动效流程.md` 第三节；推荐先 `scene2:true, frame:"Fxx", music:true`，其余按元素补）。
5. **跑自检**：`python3 check_scene.py --frames Fxx`。有 FAIL 先修锚点/掩码，不要带病渲染。
6. **渲染 + 抽帧目检**：0s / 中点 / 末帧各截一张，放大元素与建筑边线；重点看：元素是否真在动、原位有无残留、边缘有无畸变、云后天空有无脏底、车是否在车道内。
7. **记录**：把该帧的元素与参数补进 `呼吸感动效流程.md` 第七节试跑表。

## 7. 锚点字段速查（scene2）

`breath_anchors.json` 顶层按帧号分 key；没有锚点的帧只做镜头 + 纸纹，不会乱动。

| 字段 | 说明 |
|---|---|
| `scene2` / `frame` / `music` | 声明走 scene2；`frame` 用于去 `shots.json` 取 z/c、`features.json` 取鼓点 |
| `camera` | 可选覆盖：`beat_amp`（鼓点脉冲幅度）、`beat_attack`、`beat_tau`；`z0/z1/c0/c1` 缺省取 shots |
| `cloud_rule` / `cloud_dark_th` / `cloud_dark_ymax` | 云分割规则；`dark` 为 F01 蓝灰云（暖度 `R−B<th` 且 `y<ymax*H`） |
| `elements[]` | 元素列表（见下） |
| `horizon_glow` / `road_bands` | 原图天边橙光 / 路面暖光带范围（归一化） |
| `light_spots[]` | `{box:[x0,y0,x1,y1], strength, period, phase}` 局部光斑呼吸 |
| `window_lights[]` | `{x,y,w,h,period,phase,gain}` 原图窗格位置，错相开/关 |
| `chimney` | `[x,y]` 归一化烟囱口坐标（必须实测顶部中心） |
| `motes` / `grain` / `seed` | 浮尘数量 / 纸纹强度 / 随机种子 |

`elements[]` 各类型：

| type | 必填/常用字段 | 运动方式 |
|---|---|---|
| `cloud` | `box_px`, `drift`（5s 位移 px）, `start` | 整朵水平漂移（独立 sprite，云后天已补全） |
| `bird` | `box_px`, `drift`, `bob`, `freq`, `phase`, `deg` | 整只平移（含轻微起伏/俯仰） |
| `fabric` | `box_px`, `pivot_px`, `deg`, `period`, `phase`, `keep`, `occluder_px`, `mask_drop` | 绕固定端小角度摆动/微位移 |
| `foliage` | `box_px`, `pivot_px`, `deg`, `period`, `phase`, `keep` | 绕根端刚性旋转 |
| `hair` | `box_px`, `pivot_px`, `deg`, `period`, `phase`, `variant` | 绕发根刚性旋转，其余身体不动 |
| `car` | `box_px`, `x/y`（落位中心）, `src_x/src_y`, `lane_ref`, `anchor_y`, `lane_slope`, `sign`, `v`, `pivot_px`, `keep`, `erase_road`, `mask_open` | 沿车道平移并等比缩放；`erase_road` 用逐行重建替换 inpaint（F01 专用） |

其它可选：`variant`（SAM2 候选里取第几个）、`keep`（`largest`/`all`）、`mask_drop`（挖掉误选区域，像素框）、`occluder_px`（前景遮挡物如路灯杆，不纳入 sprite 擦除）。

## 8. 已验收的三帧（照抄它们的配置当模板）

| 帧 | 场景 | 已配置元素/动效 | 关键经验 |
|---|---|---|---|
| F01 | 城市俯瞰街巷 | 6 朵蓝灰云 sprite + 1 辆原图黑车沿右车道远去 + 烟囱白烟 + 3 处窗灯 + 光带呼吸 + 边线光 | 云用 `cloud_rule:"dark"`；车必须按拟合车道中线（虚线/路缘两线求中点）落位；擦除用 `reconstruct_road`；烟囱口必须实测顶部 |
| F02 | 街巷背影 | 4 朵亮白云 + 4 只飞鸟 + 3 块布幔 + 3 处植物 + 发梢 + 3 光斑 + 浮尘 | 亮白云用默认规则；布幔要排除路灯杆（`occluder_px`）和误选块（`mask_drop`）；人物身体不参与运动，只头发转 1.8° |
| F09 | 街角少女（封面基准） | 仅镜头（z 1.06→1.16 + 鼓点脉冲）+ 3 处光斑呼吸 + 浮尘 | 原图没有云/车/鸟就不加；光斑只做局部提亮 |

## 9. 专门踩过的坑（除 `呼吸感动效流程.md` 第 4 节外的补充）

- **车“走最边上、和停放车穿模”**：原图两辆黑车是贴路缘停的。若直接让它们沿路缘线走，会一直压线并撞上前方那辆静止车。做法：保留前方静止车不动；只接替最近的一辆；从原图拟合「橙色虚线」与「白色路缘线」两条直线，取中点作为右车道中线（F01 的 `road_fit` 已写入拟合系数）；用 `check_scene.py` 的车道检查兜底。
- **烟“和烟囱分开”**：`chimney` 必须是烟囱**口**的像素坐标（F01 实测 `(0.1743, 0.3094)`），不是楼体中心或旧值。
- **云移动后露出彩虹竖条**：云后天空必须用两侧天空插值 + 大窗口均值 + σ≈6 模糊；不能逐列斜率外推。
- **元素抠像把背景带进去**：用 SAM 先看叠加图，再调 `keep`/`variant`/`mask_drop`；`check_scene.py` 会报「掩码几乎铺满框」的 WARN。
- **鸟“没动”**：不要用局部 remap 位移场；必须是抠出 sprite → 原位 inpaint → 贴到新位（`breath_scene2.py` 已实现）。
- **人物特写衣服别动**：只对 `hair` 元素给发根支点，身体/衣服完全静止；**室内/车内无风一律不加头发摆动**，户外按多缕、小角度（0.8–1.1°）、长周期（3.6–4.1s）、错相微摆；光斑须缓慢漂移、浮尘须可见（40–48 粒含光尘）。
- **别再看渲染视频找 bug**：先跑 `check_scene.py`，再用抽帧放大图目检。

## 10. 剩余工作

1. **F10–F40 逐帧铺**：每帧按第 6 节 SOP（约 2–3 次交互/帧）。建议顺序：先 F03–F10 出样片给用户验收，再批量。
2. **每帧注意**：`shots.json` 的 `fx` 只是旧渲染器的提示（如 `leaves`/`lamp`/`motes`），**是否真的有元素以静帧画面为准**。
3. **全曲合片（尚未做）**：
   - 用 `breath_scene2.py` 的镜头/元素层替代 `handoff/renderer/plates.py` 里的整帧缩放 + fx 叠加；
   - 保留 `shots.json` 的镜头时长、叠化转场（`td`）、`lyrics.py` 的三行双语字幕、片头标题卡/片尾署名；
   - 按 `render_all.sh` 的流程：分段渲染 → concat → 合 `master.wav` → 出副歌短版；
   - 全曲画幅 1080×1920；进入全曲阶段再升分辨率（样片用 720×1280 即可）。
4. KTV 式细节：`handoff/audio/rows.json` 的 36 条双语字幕时间轴未改。

## 11. 给下一个 AI 的开场提示词（可直接粘贴）

> 你是《水泥季节》MV 的动效工程师。先读 `SKILL.md`、`NEXT_AI_HANDOFF.md`、`呼吸感动效流程.md`，然后跑 `python3 check_scene.py` 确认环境。当前 F01–F09 已验收，其余 F10–F40 未做。请严格按 `NEXT_AI_HANDOFF.md` 第 6 节 SOP 逐帧补锚点：先读 `handoff/audio/shots.json` 的镜头参数，放大静帧量像素坐标，写 `breath_anchors.json`，跑 `check_scene.py`，再渲染 720×1280 样片并抽帧检查。禁止逐像素深度 remap、禁止新增原图没有的元素、元素只做刚体运动。先从 F10 开始，做完一批给我看。
