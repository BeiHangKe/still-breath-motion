"""
场景内部分层自发光构建器 v2（无矩形边界 / 壁纸级柔和）
=====================================================
从每帧真实发光体（灯芯、窗格、夕阳、霓虹、月亮）提取发光核，
光晕在整帧尺度做各向同性高斯衰减，并在人物保护区柔和遮挡，
保证 alpha 在任意方向上平滑归零，绝无可见矩形裁切边。

产出（每帧）：
  layers/Fxx/L3_self_core.png   RGBA：真实发光核（预乘色，screen 叠加）
  layers/Fxx/L3_self_halo.png   RGBA：全帧径向柔和光晕（预乘色，已避开人物）
  layers/light_sources.json     每帧光源参数（相位/周期/强度/大包围盒）
"""
import cv2, glob, json, math, os, sys
import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import build_layers as BL

W, H = BL.W, BL.H
LAYERS = BL.LAYERS
A = BL.ANCHORS


def _norm_box(box):
    return [int(round(v * (W if k % 2 == 0 else H))) for k, v in enumerate(box)]


def _extract_core(src, box, subj_block):
    """只在紧框内取真实高亮发光核；光晕不在此处计算，避免截断成方块。"""
    x0, y0, x1, y1 = box
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    patch = src[y0:y1, x0:x1]
    lum = 0.299 * patch[:, :, 0] + 0.587 * patch[:, :, 1] + 0.114 * patch[:, :, 2]
    hi = float(np.percentile(lum, 97))
    lo = float(np.percentile(lum, 50))
    thr = max(0.62, min(0.96, lo + 0.84 * (hi - lo) + 0.08))
    core = np.clip((lum - thr) / max(0.04, hi - thr), 0, 1) ** 1.6
    core = cv2.GaussianBlur(core.astype(np.float32), (0, 0), 0.8)
    core[core < 0.24] = 0
    if float((core > 0.25).sum()) < 10:
        return None
    n, lab, stats, _ = cv2.connectedComponentsWithStats((core > 0.25).astype(np.uint8), 8)
    if n <= 1:
        return None
    keep = np.zeros_like(core)
    for k in range(1, n):
        if stats[k, cv2.CC_STAT_AREA] >= 10:
            keep[lab == k] = 1
    core *= keep
    core *= (1 - subj_block[y0:y1, x0:x1])
    if float((core > 0.20).sum()) < 10:
        return None
    wsum = float(core.sum())
    color = (patch * core[:, :, None]).sum(axis=(0, 1)) / max(1e-5, wsum)
    if color.max() < 0.12:
        return None
    mx = float(color.max())
    color = np.clip(color / max(mx, 0.6), 0, 1)
    ys, xs = np.mgrid[y0:y1, x0:x1]
    cx = float((xs * core).sum() / max(1e-5, wsum))
    cy = float((ys * core).sum() / max(1e-5, wsum))
    return dict(box=[int(x0), int(y0), int(x1), int(y1)], core=core, color=color,
                cx=cx, cy=cy, area=float((core > 0.25).sum()), lum=hi)


def build_frame(frame):
    still = BL.B.still_path(frame) if hasattr(BL.B, 'still_path') else glob.glob(
        os.path.join(ROOT, 'handoff/assets/stills', frame + '.*'))[0]
    src = BL.imread_rgb(still)
    # 人物遮挡：L1 层已取消实心覆盖，改用人工标定的人物框矩形兜底，
    # 防止白衬衫/肤色被自动高亮连通域当成发光体、也防止光晕糊在脸和身体上。
    box = BL.SUBJECT_BOX.get(frame)
    subj_block = np.zeros((H, W), np.float32)
    if box:
        bx0, by0, bx1, by1 = box
        subj_block[max(0, by0 - 10):min(H, by1 + 10), max(0, bx0 - 10):min(W, bx1 + 10)] = 1.0
    subj_fade = np.clip(cv2.GaussianBlur(subj_block, (0, 0), 4.0), 0, 1)

    a = A[frame]
    boxes = [_norm_box(s['box']) for s in a.get('light_spots', [])]
    for wl in a.get('window_lights', []):
        boxes.append([int(wl['x'] * W), int(wl['y'] * H),
                      int((wl['x'] + wl['w']) * W), int((wl['y'] + wl['h']) * H)])

    hsv = cv2.cvtColor((src * 255).astype(np.uint8), cv2.COLOR_RGB2HSV)
    Hh, S, V = cv2.split(hsv)
    bright = (((V > 238) & (S < 120)) | ((V > 215) & (S > 140))).astype(np.uint8)
    bright[subj_block > 0] = 0
    n, lab, stats, _ = cv2.connectedComponentsWithStats(bright, 8)
    auto = []
    for k in range(1, n):
        x, y, bw, bh, area = stats[k]
        if 120 <= area <= 6000 and 10 <= bw <= 180 and 10 <= bh <= 180:
            b = [int(max(0, x - 3)), int(max(0, y - 3)),
                 int(min(W, x + bw + 3)), int(min(H, y + bh + 3))]
            if not any(abs((b[0] + b[2]) / 2 - (q[0] + q[2]) / 2) < 40
                       and abs((b[1] + b[3]) / 2 - (q[1] + q[3]) / 2) < 40 for q in boxes):
                auto.append((area, b))
    auto.sort(reverse=True)
    boxes += [b for _, b in auto[:3]]

    cands = []
    for b in boxes:
        r = _extract_core(src, b, subj_block)
        if r is not None:
            cands.append(r)
    cands.sort(key=lambda r: r['area'] * r['lum'], reverse=True)
    chosen = []
    for r in cands:
        if any(abs(r['cx'] - c['cx']) < 55 and abs(r['cy'] - c['cy']) < 55 for c in chosen):
            continue
        chosen.append(r)
        if len(chosen) >= 5:
            break

    core_out = np.zeros((H, W, 3), np.float32)
    core_a = np.zeros((H, W), np.float32)
    halo_out = np.zeros((H, W, 3), np.float32)
    halo_a = np.zeros((H, W), np.float32)
    sources = []
    for i, r in enumerate(chosen):
        x0, y0, x1, y1 = r['box']
        c = r['core']
        core_out[y0:y1, x0:x1] = np.maximum(core_out[y0:y1, x0:x1], c[:, :, None] * r['color'][None, None, :])
        core_a[y0:y1, x0:x1] = np.maximum(core_a[y0:y1, x0:x1], c)
        # 光晕在整帧尺度生成：高斯自然衰减到 0，绝无矩形裁切边
        full_c = np.zeros((H, W), np.float32)
        full_c[y0:y1, x0:x1] = c
        sigma = float(np.clip(max(x1 - x0, y1 - y0) * 0.26, 14, 42))
        h = cv2.GaussianBlur(full_c, (0, 0), sigma)
        if h.max() > 0:
            h = h / float(h.max())
        h = (h ** 1.65) * (1 - subj_fade)
        # 大包围盒以加速渲染；边缘再乘径向窗强制归零，杜绝任何可见矩形
        pad = int(4.2 * sigma)
        bx0, by0 = max(0, int(r['cx']) - pad), max(0, int(r['cy']) - pad)
        bx1, by1 = min(W, int(r['cx']) + pad), min(H, int(r['cy']) + pad)
        yy, xx = np.mgrid[by0:by1, bx0:bx1]
        rr = np.sqrt(((xx - r['cx']) / max(1, pad)) ** 2 + ((yy - r['cy']) / max(1, pad)) ** 2)
        win = np.clip(1 - rr, 0, 1) ** 2
        hh = h[by0:by1, bx0:bx1] * win
        halo_out[by0:by1, bx0:bx1] = np.maximum(
            halo_out[by0:by1, bx0:bx1], hh[:, :, None] * r['color'][None, None, :])
        halo_a[by0:by1, bx0:bx1] = np.maximum(halo_a[by0:by1, bx0:bx1], hh)
        sources.append(dict(box=[bx0, by0, bx1, by1], color=[round(float(v), 3) for v in r['color']],
                            phase=round(1.618 * i + 0.4, 3),
                            period=round(3.4 + 0.6 * (i % 4), 2),
                            gain=round(0.16 + 0.025 * (i % 3), 3),
                            area=int(r['area'])))

    # 以「发光色 × alpha」存 RGB，渲染端用 screen 叠加，保证只提亮不涂黑
    BL.save_rgba(os.path.join(LAYERS, frame, 'L3_self_core.png'), core_out, core_a)
    BL.save_rgba(os.path.join(LAYERS, frame, 'L3_self_halo.png'), halo_out, halo_a)
    return sources


def main():
    out = {}
    for i in range(1, 41):
        f = 'F%02d' % i
        out[f] = build_frame(f)
        print(f, 'self-emissive sources', len(out[f]), flush=True)
    json.dump(out, open(os.path.join(LAYERS, 'light_sources.json'), 'w'), ensure_ascii=False, indent=1)
    print('TOTAL sources', sum(len(v) for v in out.values()))


if __name__ == '__main__':
    main()
