"""
场景内部分层自发光构建器
========================
不再把光斑/光晕整幅贴在画面上，而是先从静帧里把**发光体本身**（灯芯、窗格、
夕阳、霓虹、屏幕、车灯）抠成独立自发光核心层，再生成受人物遮挡的**场景内光晕**，
渲染时由音乐节拍驱动明暗呼吸，让光影真的发生在场景内部。

产出（每帧）：
  layers/Fxx/L3_self_core.png   RGBA：仅发光体核心（随节拍闪烁）
  layers/Fxx/L3_self_halo.png   RGBA：场景内扩散光晕，已扣除人物遮挡
  layers/light_sources.json     每帧各光源参数（颜色/相位/强度/半径）
"""
import cv2, glob, json, os, sys
import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import build_layers as BL

W, H = BL.W, BL.H
LAYERS = BL.LAYERS
A = BL.ANCHORS


def _norm_box(box):
    return [int(round(v * (W if k % 2 == 0 else H))) for k, v in enumerate(box)]


def _extract_source(src, box, subj_block):
    """在指定框内提取真实发光体核心与各向同性光晕。"""
    x0, y0, x1, y1 = box
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    patch = src[y0:y1, x0:x1]
    lum = 0.299 * patch[:, :, 0] + 0.587 * patch[:, :, 1] + 0.114 * patch[:, :, 2]
    hi = float(np.percentile(lum, 97))
    lo = float(np.percentile(lum, 50))
    # 只取最亮的发光体本身，不把被照亮的墙面/地面当成光源
    thr = max(0.50, min(0.94, lo + 0.80 * (hi - lo) + 0.06))
    core = np.clip((lum - thr) / max(0.05, hi - thr), 0, 1) ** 1.45
    core = cv2.GaussianBlur(core.astype(np.float32), (0, 0), 1.0)
    core[core < 0.22] = 0
    if float((core > 0.25).sum()) < 12:
        return None
    n, lab, stats, _ = cv2.connectedComponentsWithStats((core > 0.25).astype(np.uint8), 8)
    if n <= 1:
        return None
    keep = np.zeros_like(core)
    for k in range(1, n):
        if stats[k, cv2.CC_STAT_AREA] >= 12:
            keep[lab == k] = 1
    core *= keep
    # 光源色：取发光核的原图加权平均，偏白时略带暖调，保持画面原有色彩倾向
    wsum = float(core.sum())
    color = (patch * core[:, :, None]).sum(axis=(0, 1)) / max(1e-5, wsum)
    if color.max() < 0.08:
        return None
    mx = float(color.max())
    color = np.clip(color / max(mx, 0.5), 0, 1)
    # 场景内光晕：发光核高斯扩散，并严格扣除人物遮挡，不穿透脸与身体
    sigma = float(np.clip(max(x1 - x0, y1 - y0) * 0.28, 16, 52))
    halo = cv2.GaussianBlur(core, (0, 0), sigma)
    if halo.max() > 0:
        halo = halo / float(halo.max())
    halo = halo ** 1.35
    sb = subj_block[y0:y1, x0:x1]
    core *= (1 - sb)
    halo *= (1 - sb)
    return dict(box=[int(x0), int(y0), int(x1), int(y1)], core=core, halo=halo, color=color,
                sigma=sigma, area=float((core > 0.25).sum()), lum=float(hi))


def build_frame(frame):
    still = BL.B.still_path(frame) if hasattr(BL.B, 'still_path') else glob.glob(
        os.path.join(ROOT, 'handoff/assets/stills', frame + '.*'))[0]
    src = BL.imread_rgb(still)
    L1 = os.path.join(LAYERS, frame, 'L1_subject.png')
    subj_a = cv2.imread(L1, cv2.IMREAD_UNCHANGED)[:, :, 3].astype(np.float32) / 255
    # 人物遮挡保护：膨胀 10px，光晕绕过人物轮廓
    subj_block = cv2.dilate((subj_a > 0.05).astype(np.uint8), np.ones((21, 21), np.uint8)).astype(np.float32)

    a = A[frame]
    boxes = [_norm_box(s['box']) for s in a.get('light_spots', [])]
    for wl in a.get('window_lights', []):
        boxes.append([int(wl['x'] * W), int(wl['y'] * H),
                      int((wl['x'] + wl['w']) * W), int((wl['y'] + wl['h']) * H)])

    # 自动补检画面里客观存在、但锚点未登记的高光源（太阳/灯/霓虹/屏幕）
    hsv = cv2.cvtColor((src * 255).astype(np.uint8), cv2.COLOR_RGB2HSV)
    Hh, S, V = cv2.split(hsv)
    bright = (((V > 235) & (S < 130)) | ((V > 205) & (S > 140))).astype(np.uint8)
    bright[subj_block > 0] = 0
    n, lab, stats, _ = cv2.connectedComponentsWithStats(bright, 8)
    auto = []
    for k in range(1, n):
        x, y, bw, bh, area = stats[k]
        if 150 <= area <= 8000 and 10 <= bw <= 200 and 10 <= bh <= 200:
            b = [int(max(0, x - 4)), int(max(0, y - 4)),
                 int(min(W, x + bw + 4)), int(min(H, y + bh + 4))]
            if not any(abs((b[0] + b[2]) / 2 - (q[0] + q[2]) / 2) < 40
                       and abs((b[1] + b[3]) / 2 - (q[1] + q[3]) / 2) < 40 for q in boxes):
                auto.append((area, b))
    auto.sort(reverse=True)
    boxes += [b for _, b in auto[:3]]

    # 提取候选后按发光核面积与亮度取前 8 个真实光源，避免满屏乱闪
    cands = []
    for b in boxes:
        r = _extract_source(src, b, subj_block)
        if r is not None:
            cands.append(r)
    cands.sort(key=lambda r: r['area'] * r['lum'], reverse=True)
    chosen = []
    for r in cands:
        x0, y0, x1, y1 = r['box']
        if any(abs((x0 + x1) / 2 - (s[0] + s[2]) / 2) < 55
               and abs((y0 + y1) / 2 - (s[1] + s[3]) / 2) < 55 for s in [c['box'] for c in chosen]):
            continue
        chosen.append(r)
        if len(chosen) >= 8:
            break

    core_out = np.zeros((H, W, 3), np.float32)
    core_a = np.zeros((H, W), np.float32)
    halo_out = np.zeros((H, W, 3), np.float32)
    halo_a = np.zeros((H, W), np.float32)
    sources = []
    for i, r in enumerate(chosen):
        x0, y0, x1, y1 = r['box']
        c, h = r['core'], r['halo']
        core_out[y0:y1, x0:x1] = np.maximum(core_out[y0:y1, x0:x1], c[:, :, None] * r['color'][None, None, :])
        core_a[y0:y1, x0:x1] = np.maximum(core_a[y0:y1, x0:x1], c)
        halo_out[y0:y1, x0:x1] = np.maximum(halo_out[y0:y1, x0:x1], h[:, :, None] * r['color'][None, None, :])
        halo_a[y0:y1, x0:x1] = np.maximum(halo_a[y0:y1, x0:x1], h)
        sources.append(dict(box=r['box'], color=[round(float(v), 3) for v in r['color']],
                            phase=round(1.618 * i + 0.4, 3),
                            period=round(3.2 + 0.55 * (i % 4), 2),
                            gain=round(0.30 + 0.05 * (i % 3), 3),
                            area=int(r['area'])))

    # 以「发光色 × alpha」存 RGB，渲染端用 screen 叠加，保证只提亮不涂黑
    BL.save_rgba(os.path.join(LAYERS, frame, 'L3_self_core.png'), core_out, core_a)
    BL.save_rgba(os.path.join(LAYERS, frame, 'L3_self_halo.png'), halo_out, halo_a)
    return sources


def main():
    out = {}
    for i in range(1, 41):
        f = f'F{i:02d}'
        out[f] = build_frame(f)
        print(f, 'self-emissive sources', len(out[f]), flush=True)
    json.dump(out, open(os.path.join(LAYERS, 'light_sources.json'), 'w'), ensure_ascii=False, indent=1)
    print('TOTAL sources', sum(len(v) for v in out.values()))


if __name__ == '__main__':
    main()
