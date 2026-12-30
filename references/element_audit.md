# 逐帧可动元素盘点清单（环节③强制前置步骤）

> 原则：**先逐张看原图盘点所有客观存在的可动要素，再决定做不做、怎么做**；禁止「用户点到哪才补哪」。
室内/车内：头发、衣摆、窗帘一律不动，只做光斑/浮尘/窗灯/镜头呼吸；户外：头发、树叶、纸张、飞鸟、云、悬空肢体按实际画面登记。

## 盘点与验收流程（每帧必做）

1. 生成 8 帧一页的联系表（360×640/格，带帧号）逐张目视，列出该帧真实存在的鸟、纸片、落叶、树叶、藤蔓、户外头发、云、窗帘/流苏、灯笼、雨滴、涟漪、车流、光束。
2. 对候选元素用带 100px 网格的 720×1280 放大图量坐标，禁止从缩略图目测估框（曾多次框偏到椅背、灯柱、扶手、裤脚、脸）。
3. 每个框跑 SAM2.1 三个候选 variant，先看 IoU 与人物主体 mask 重叠率，再拼候选叠加图目视选 variant；`type=limb` 需整块让渡给 L2，其余重叠率 >45% 的元素一律剔除。
4. 重建分层后生成「全 L2 红色叠加验收图」（8 帧/页）逐页目视，任何误含脸、衣服、裤脚、墙面、扶手、静态结构的元素必须重框或删除，再做 `qa_layers.py`。
5. 验收标准：`pass=40, warn=0, fail=0`，且叠加图上每一块红色都能在原图找到对应的真实可动物体。

## 《水泥季节》40 帧盘点结果

| 帧 | L2 可动元素 | 光效 / 其他 | 浮尘 |
|---|---|---|---|
| F01 | cloudL, cloudBand, cloudR, cloudMid, cloudLowR, cloudLow2, carNear | 云(dark), 窗灯, 地平光, 炊烟 | 58 |
| F02 | cloudL, cloudR, cloudMid, cloudSunR, bird1, bird3, bird4, awning, plantL, plantOr, plantR, hair | 地平光 | 60 |
| F03 | leafL, leafTop, leafMid | — | 61 |
| F04 | curtain | — | 62 |
| F05 | plantL | 光束×1 | 63 |
| F06 | — | 窗灯 | 64 |
| F07 | — | — | 58 |
| F08 | — | — | 59 |
| F09 | hairStrandA, hairStrandB, plantFG | — | 60 |
| F10 | plantRed | 光束×1 | 61 |
| F11 | — | — | 62 |
| F12 | hair1, coat1, cloudM, plantFG | — | 63 |
| F13 | lantern | 光束×1 | 64 |
| F14 | — | — | 58 |
| F15 | hair1, plantTop, plantBot | 光束×1 | 59 |
| F16 | — | — | 60 |
| F17 | — | 窗灯, 雨滴 | 61 |
| F18 | photo1 | — | 62 |
| F19 | — | 光束×1 | 63 |
| F20 | hair1, vineL, vineR, plantBL, plantBR | 光束×1 | 64 |
| F21 | coat1, plantBL, plantBR | — | 58 |
| F22 | legSwing | 窗灯 | 59 |
| F23 | hair1, coat1, plantBL, plantBR | — | 60 |
| F24 | hair1, paper1, bird1, plantTL | — | 61 |
| F25 | hair1, plantTL, plantBL, plantBR | 光束×1 | 62 |
| F26 | hair1, paperA, paperB, plantTL, plantBL | 光束×1 | 63 |
| F27 | hair1, coat1, plantBL | 光束×1 | 64 |
| F28 | plantTR, plantBL, plantBR | — | 58 |
| F29 | — | 光束×1 | 59 |
| F30 | — | 光束×1 | 60 |
| F31 | cloudL, cloudR | 窗灯 | 61 |
| F32 | hair1, cloudL, cloudR, plantBL | — | 62 |
| F33 | hair1, plantBL | — | 63 |
| F34 | — | 光束×1 | 68 |
| F35 | hair1 | 光束×1 | 58 |
| F36 | coat1, plantBR | 光束×1, 窗灯 | 59 |
| F37 | — | 光束×1, 涟漪 | 60 |
| F38 | hair1, vineTL, bird1, plantBR | 光束×1 | 61 |
| F39 | cloudL, cloudR | — | 62 |
| F40 | plantBL, plantBR | 光束×1, 窗灯, 地平光 | 63 |

当前共 **58 个通过人物保护区互斥验收的 L2 可动元素**，覆盖 23/40 帧；另有 109 个场景内部自发光源（每帧 0–5 个）随音乐节拍错相呼吸。发丝一律不做、任何触碰人物保护区的元素一律剔除，人物层完整不挖洞，墙面/石柱/红布/人脸等静止结构绝对不动。
