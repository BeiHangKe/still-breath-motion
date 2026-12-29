---
name: 静帧呼吸感动效
description: 把静态插画、海报、绘本或分镜变成有呼吸感的短镜头视频：整幅相似变换镜头 + 原图元素 sprite 刚体运动 + 光/烟/浮尘呼吸，零畸变、零新增物体。适配剪纸、扁平、水彩等风格，支持竖版与横版，可配合音乐节拍，也可无音频独立渲染。
---

# 静帧呼吸感动效（still-breath-motion）

把一张静态插画变成「活起来」的镜头，同时**完全不破坏原图构图**：不生成新物体、不改画风、不拉弯硬边。

核心思路是三件事叠加：

1. **整幅相似变换镜头**：缩放 + 平移用同一个矩阵作用于全画面，叠加音乐鼓点脉冲做「呼吸」。直线永远直，零畸变。
2. **原图元素 sprite 刚体运动**：先精确抠出画面里本来就有的可动元素（云、鸟、车、布幔、枝叶、头发、光影……），擦净原位，再以刚体平移 / 绕固定端小角度旋转 / 等比缩放贴回新位置。元素与背景永不脱节。
3. **光与氛围呼吸**：在原图已有光带/天边光/窗灯/烟/浮尘上做局部提亮与缓慢漂移；纸纹锁定屏幕坐标系，质感稳定。

风格（剪纸、扁平几何、水彩、厚涂、像素等）**只是参数预设**：决定抠像规则（硬边或羽化、颜色分割或 SAM）、光带强度、纸纹、运动幅度。《水泥季节》的剪纸风是内置案例之一，不是本技能的名字或边界。

## 何时使用

- 给插画 / 分镜 / 海报 / MV 静帧加「呼吸感」局部动画，输出 MP4 样片；
- 已有静帧序列，需要逐帧补元素锚点或批量渲染；
- 排查「建筑拉弯 / 元素脱轨 / 穿模 / 没动 / 抠像脏边 / 分层错位」；
- 把多帧合成为带音频与字幕的完整短片。

## 快速开始

### 1. 无音乐，单张图先跑通

新建 `anchors.json`，只写镜头与氛围（不写元素就绝不会凭空生成任何东西）：

```json
{
  "camera": {"z0": 1.0, "z1": 1.06, "beat_amp": 0.0},
  "grain": 1.0,
  "horizon_glow": {"y": 0.42, "strength": 0.08}
}
```

```bash
python3 breath_scene2.py --still your.png --anchors anchors.json --out preview.mp4 --dur 5
python3 check_scene.py --stills . --anchors anchors.json --frames your
```

### 2. 配音乐节拍

准备两份可选数据（格式见 `presets/concrete-season/`）：

- `shots.json`：镜头排程，每项含 `p`（帧名）、`t0`/`t1`、`z`: `[z0, z1]`、`c`: `[[cx0, cy0], [cx1, cy1]]`
- `features.json`：`beat_times`（秒）、`rms`、`bpm`、`bin_seconds`

```bash
python3 breath_scene2.py --still your.png --anchors anchors.json \
  --shots shots.json --features features.json --out preview.mp4 --dur 5
```

### 3. 加元素动画

在每个元素上实测坐标（放大加网格量像素），写进锚点：先抠 sprite → 擦原位 → 刚体贴回。字段说明与运动配方见 `references/method.md`，完整可运行示例见 `presets/concrete-season/breath_anchors.json`。

## 可复现案例：《水泥季节》剪纸风

`presets/concrete-season/` 内含锚点、镜头排程、鼓点特征与详细交接说明，配齐原静帧即可复现已验收的 F01 / F02 / F09 样片：

```bash
python3 breath_scene2.py --still <静帧目录>/F01.jpg \
  --anchors presets/concrete-season/breath_anchors.json \
  --shots presets/concrete-season/shots.json \
  --features presets/concrete-season/features.json \
  --out F01_呼吸感.mp4 --dur 5
```

新项目直接复制该目录为 `presets/<你的项目>/`，按目标风格替换抠像与光带参数。

## 红线（绝不违反）

- **不用逐像素深度 remap / 位移场**：同色面内位移不均必然拉弯剪纸硬边、让远处建筑起波纹；镜头只做整幅相似变换。
- **不新增原图没有的元素**：车、鸟、人、云、光斑都必须在原图里先定位到，再「抠出 → 擦除 → 贴回」。
- **元素只做刚体运动**：整只平移 / 绕固定端小角度旋转 / 等比缩放，禁止拉伸压缩。
- **云等大面积元素独立成 sprite**：背后天空先逐列插值补干净，绝不整条平移天空带。
- **车辆沿实测车道中线**：只接替原图车辆，前方静止车不动；车道线用像素拟合，禁止凭感觉。
- **坐标必须实测**：放大加网格量像素；写完先跑 `check_scene.py` 自检再渲染。

## 文件地图

| 文件 | 作用 |
|---|---|
| `breath_scene2.py` | ★ 主渲染管线：sprite 抠像 + 刚体运动 + 音乐节拍镜头 |
| `check_scene.py` | 渲染前自检：抠像健康度、擦除波及、出画、车道约束、镜头缩放 |
| `breath_pipeline.py` | 公共工具（ffmpeg 探测、缓存、绘制原语） |
| `references/method.md` | 通用方法论、锚点字段、运动配方、坑清单与自检清单 |
| `presets/concrete-season/` | 《水泥季节》剪纸风案例（锚点 / shots / features / 交接说明） |
