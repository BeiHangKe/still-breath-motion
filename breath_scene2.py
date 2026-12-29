"""
《水泥季节》静帧「呼吸感」动效管线 v2（SAM 抠像 sprite + 音乐节拍镜头）
=====================================================================
与 v1 的区别：
  1) 所有可动元素（云 / 飞鸟 / 布幔 / 灌木 / 头发）都用 SAM2 精确抠像成 sprite，
     先在场景坐标里做刚体运动，再统一做镜头变换——元素与背景永不脱节、永不变形。
  2) 不再用深度阈值平移天空；云是独立 sprite，山、塔、太阳完全不受影响。
  3) 镜头运动来自 shots.json 的 z/c（按音乐段落设计），叠加 features.json 的
     鼓点衰减脉冲做「呼吸」，近远整体相似变换（直线永远是直线）。
  4) 光带呼吸、光斑呼吸都在场景坐标完成；纸纹与浮尘锁定屏幕坐标系。
"""
import argparse, cv2, numpy as np, json, math, os, subprocess, time, sys
from PIL import Image

from breath_pipeline import (FF, CACHE, rz, screen_patch, dot, soft_box,
                             GLOW_WARM, GLOW_HEAD, GLOW_RED, GLOW_SMOKE)

ROOT = os.path.dirname(os.path.abspath(__file__))
SHOTS_PATH = os.path.join(ROOT, 'handoff/audio/shots.json')
FEATURES_PATH = os.path.join(ROOT, 'handoff/features.json')
MASK_CACHE = os.path.join(CACHE, 'masks')

_SAM = None


def sam():
    global _SAM
    if _SAM is None:
        from transformers import Sam2Model, Sam2Processor
        name = 'facebook/sam2.1-hiera-tiny'
        proc = Sam2Processor.from_pretrained(name)
        model = Sam2Model.from_pretrained(name).eval()
        _SAM = (proc, model)
    return _SAM


def _clean_mask(m, keep='all'):
    m = (m > 0).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    if n > 1:
        areas = st[1:, cv2.CC_STAT_AREA]
        mx = areas.max()
        thr = mx * 0.5 if keep == 'largest' else max(6, mx * 0.015)
        out = np.zeros_like(m)
        for i, a in enumerate(areas, 1):
            if a >= thr:
                out[lab == i] = 1
        m = out
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    # 填洞（从边界洪泛，未到达的 0 像素为内部孔）
    h, w = m.shape
    ff = np.zeros((h + 2, w + 2), np.uint8)
    ff[1:-1, 1:-1] = m
    pad = np.zeros((h + 4, w + 4), np.uint8)
    pad[2:-2, 2:-2] = m
    cv2.floodFill(pad, None, (0, 0), 2)
    holes = (pad[2:-2, 2:-2] == 0)
    m[holes] = 1
    return m


def get_mask(key, el, box, still, W, H):
    os.makedirs(MASK_CACHE, exist_ok=True)
    name = el['name']
    p = os.path.join(MASK_CACHE, f'{key}__{name}.npy')
    if os.path.exists(p):
        return np.load(p)
    import torch
    proc, model = sam()
    img = Image.open(still).convert('RGB').resize((W, H), Image.LANCZOS)
    inp = proc(images=img, input_boxes=[[list(box)]], return_tensors='pt')
    with torch.no_grad():
        out = model(**inp)
    pm = proc.post_process_masks(out.pred_masks, inp['original_sizes'])[0][0]
    scores = out.iou_scores[0, 0]
    j = el.get('variant')
    if j is None:
        j = int(scores.argmax())
    m = (pm[j].numpy() > 0).astype(np.uint8)
    m = _clean_mask(m, el.get('keep', 'all'))
    np.save(p, m)
    return m


def build_clouds(src, src_u8, cloud_els, W, H, rule='bright', dark_th=34, dark_ymax=0.288):
    """云朵用「颜色分割 + 逐列上下天空插值 + 羽化 alpha」抠像：
    云缘保留原始柔边，云后天空按上下渐变平滑补全，山/塔/太阳完全不参与。
    rule='bright'：亮白云（F02）；rule='dark'：蓝灰剪影云（F01）。"""
    hsv = cv2.cvtColor(src_u8, cv2.COLOR_RGB2HSV)
    Hh, S, V = hsv[:, :, 0].astype(int), hsv[:, :, 1].astype(int), hsv[:, :, 2].astype(int)
    if rule == 'dark':
        rb = src_u8[:, :, 0].astype(np.int16) - src_u8[:, :, 2].astype(np.int16)
        yy = np.arange(H)[:, None]
        core = ((rb < dark_th) & (yy < int(dark_ymax * H))).astype(np.uint8)
        core = cv2.morphologyEx(core, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        core = cv2.morphologyEx(core, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    else:
        core = ((S < 88) & (V > 185) & (Hh < 40)).astype(np.uint8)
        core[int(0.186 * H):] = 0          # 太阳与近地暖雾以下是静态的
        core[:, :int(0.236 * W)] = 0       # 左侧建筑遮挡
        core = cv2.morphologyEx(core, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(core, 8)
    reg_all = np.zeros((H, W), np.uint8)
    alpha_map = {}
    warm_sky = (Hh < 45) & (V > 205) & (S > 60)
    for el in cloud_els:
        x0, y0, x1, y1 = [int(v) for v in el['box_px']]
        sub = lab[y0:y1, x0:x1]
        ids = [i for i in np.unique(sub) if i > 0 and st[i, 4] >= 60]
        if rule == 'dark' and ids:
            ids = [max(ids, key=lambda i: st[i, 4])]   # 每个框只取其中最大的一整片云
        sel_m = np.isin(lab, ids).astype(np.uint8)
        if sel_m.sum() < 30:
            alpha_map[el['name']] = (np.zeros((H, W), np.float32), np.zeros((H, W), np.uint8))
            continue
        reg = cv2.dilate(sel_m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=1)
        reg = cv2.morphologyEx(reg, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        pad = np.zeros((H + 4, W + 4), np.uint8); pad[2:-2, 2:-2] = reg
        cv2.floodFill(pad, None, (0, 0), 2)
        reg[pad[2:-2, 2:-2] == 0] = 1
        reg_all |= reg
        a = cv2.GaussianBlur(reg.astype(np.float32), (0, 0), 1.35)
        alpha_map[el['name']] = (a.astype(np.float32), reg)
    # 逐列天空上下插值，补全云后天空
    skybg = src.copy()
    if rule == 'dark':
        sky_like = (src_u8[:, :, 0].astype(np.int16) - src_u8[:, :, 2].astype(np.int16)) > 25
    else:
        sky_like = warm_sky
    for x in range(W):
        col = np.where(reg_all[:, x] > 0)[0]
        if len(col) == 0:
            continue
        for run in np.split(col, np.where(np.diff(col) > 1)[0] + 1):
            y0, y1 = int(run[0]), int(run[-1])
            ya = max(0, y0 - 1); yb = min(H - 1, y1 + 1)
            top = src[max(0, ya - 6):ya + 1, x].mean(0)
            if sky_like[yb, x] and reg_all[yb, x] == 0:
                bot = src[yb:min(H, yb + 7), x].mean(0)
                for y in range(y0, y1 + 1):
                    tt = (y - ya) / max(1, (yb - ya))
                    skybg[y, x] = top * (1 - tt) + bot * tt
            else:
                # 只有上方是天空：用平滑后的纵向梯度外推，避免单列噪声拉出竖条纹
                ya2 = max(0, ya - 20)
                g_top = src[max(0, ya - 5):ya + 1, x].mean(0)
                g_low = src[ya2:min(ya, ya2 + 6) + 1, x].mean(0) if ya > ya2 else g_top
                slope = (g_top - g_low) / max(1.0, (ya - 2) - (ya2 + 3))
                for y in range(y0, y1 + 1):
                    skybg[y, x] = np.clip(g_top + slope * (y - (ya - 2)), 0, 1)
    sm = cv2.GaussianBlur(skybg, (0, 0), 6.0)
    skybg[reg_all > 0] = sm[reg_all > 0]
    rng = np.random.default_rng(7)
    skybg = np.clip(skybg + rng.normal(0, 0.006, (H, W, 1)).astype(np.float32) * (reg_all[:, :, None] > 0), 0, 1)
    return alpha_map, skybg


def reconstruct_road(clean, src, mask, fit, W, H, seed=5):
    """擦掉停在路缘/车道上的车后，按逐行的「路面 / 路缘线 / 人行道」三段颜色重建背景，
    避免统一 inpaint 把路缘亮线抹成一片灰糊（残影会被看成一幽灵车）。"""
    a, b, y0 = fit['curb']                       # 路缘线: x = a + b*(y - y0) 像素坐标
    cw = float(fit.get('curb_w', 1.4))
    out = clean.copy()
    rng = np.random.default_rng(seed)
    ys = np.unique(np.where(mask > 0)[0])
    if len(ys) == 0:
        return out
    # 路缘线本色：从孔洞上下两侧的干净行沿路缘线采样
    rows = [y for y in list(range(ys.min() - 16, ys.min() - 2)) + list(range(ys.max() + 3, ys.max() + 18))
            if 0 <= y < H and mask[y].sum() == 0]
    cc = []
    for y in rows:
        x = int(round(a + b * (y - y0)))
        cc.append(src[y, max(0, x - 1):min(W, x + 2)].reshape(-1, 3).mean(0))
    curb_col = np.median(np.array(cc), axis=0) if cc else np.array([0.28, 0.38, 0.40], np.float32)
    for y in ys:
        row = mask[y] > 0
        xl, xr = int(np.where(row)[0].min()), int(np.where(row)[0].max())
        xc = a + b * (y - y0)
        road = np.median(src[y, max(0, xl - 12):max(1, xl - 2)], axis=0)
        walk = np.median(src[y, min(W - 1, xr + 3):min(W, xr + 8)], axis=0)
        for x in range(xl, xr + 1):
            if x < xc - cw:
                col = road
            elif x <= xc + cw:
                col = curb_col
            else:
                col = walk
            out[y, x] = np.clip(col + rng.normal(0, 0.008, 3), 0, 1)
    soft = cv2.GaussianBlur(out, (0, 0), 0.6)
    alpha = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 0.7)
    return clean * (1 - alpha[:, :, None]) + soft * alpha[:, :, None]


def prepare_scene(anchors, src, key, still, W, H):
    """抠出全部元素 sprite，并把原位置的像素修补成干净背景"""
    src_u8 = (src * 255).astype(np.uint8)
    base_bgr = cv2.cvtColor(src_u8, cv2.COLOR_RGB2BGR)
    elements = anchors.get('elements', [])
    cloud_els = [el for el in elements if el['type'] == 'cloud']
    other_els = [el for el in elements if el['type'] != 'cloud']
    clean = src.copy()
    cloud_alpha = {}
    if cloud_els:
        cloud_alpha, skybg = build_clouds(src, src_u8, cloud_els, W, H,
                                          rule=anchors.get('cloud_rule', 'bright'),
                                          dark_th=anchors.get('cloud_dark_th', 34),
                                          dark_ymax=anchors.get('cloud_dark_ymax', 0.288))
        atot = np.zeros((H, W), np.float32)
        for a, reg in cloud_alpha.values():
            atot = np.maximum(atot, reg.astype(np.float32))
        atot = cv2.GaussianBlur(atot, (0, 0), 0.6)
        clean = clean * (1 - atot[:, :, None]) + skybg * atot[:, :, None]
    masks, occ = {}, np.zeros((H, W), np.uint8)
    for el in other_els:
        bx = el['box_px']
        bx = [max(0, int(bx[0])), max(0, int(bx[1])), min(W, int(bx[2])), min(H, int(bx[3]))]
        if bx[2] <= bx[0] or bx[3] <= bx[1]:
            continue
        m = get_mask(key, el, bx, still, W, H).copy()
        for dbox in el.get('mask_drop', []):
            dx0, dy0, dx1, dy1 = [int(v) for v in dbox]
            m[dy0:dy1, dx0:dx1] = 0
        if el.get('mask_open'):
            m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            m = _clean_mask(m, el.get('keep', 'all'))
        masks[el['name']] = m
        if 'occluder_px' in el:
            x0, y0, x1, y1 = [int(v) for v in el['occluder_px']]
            sub = src_u8[y0:y1, x0:x1]
            gray = cv2.cvtColor(sub, cv2.COLOR_RGB2GRAY)
            om = cv2.dilate((gray < 82).astype(np.uint8), np.ones((3, 3), np.uint8))
            occ[y0:y1, x0:x1] |= om
    if other_els:
        er = np.zeros((H, W), np.uint8)
        road_er = np.zeros((H, W), np.uint8)
        for el in other_els:
            if el['name'] not in masks:
                continue
            mm = cv2.dilate(masks[el['name']], np.ones((3, 3), np.uint8))
            if el.get('erase_road') and anchors.get('road_fit'):
                road_er |= mm
            else:
                er |= mm
        if occ.any():
            er[occ > 0] = 0
            road_er[occ > 0] = 0
        if er.any():
            clean_bgr = cv2.inpaint(cv2.cvtColor((clean * 255).astype(np.uint8), cv2.COLOR_RGB2BGR),
                                    er * 255, 5, cv2.INPAINT_TELEA)
            clean = cv2.cvtColor(clean_bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        if road_er.any():
            clean = reconstruct_road(clean, src, road_er, anchors['road_fit'], W, H)
    sprites = []
    for el in elements:
        name = el['name']
        if el['type'] == 'cloud':
            pair = cloud_alpha.get(name)
            if pair is None or pair[0] is None:
                continue
            a = pair[0]
            if a.max() < 0.05:
                continue
            ys, xs = np.where(a > 0.03)
            x0, y0 = max(0, int(xs.min()) - 2), max(0, int(ys.min()) - 2)
            x1, y1 = min(W, int(xs.max()) + 3), min(H, int(ys.max()) + 3)
            aa = a[y0:y1, x0:x1]
            rgb = src[y0:y1, x0:x1]
            sprites.append(dict(el=el, name=name, alpha=aa, premult=rgb * aa[:, :, None],
                                sx0=x0, sy0=y0, mx=float(xs.mean()), my=float(ys.mean())))
            continue
        m = masks.get(name)
        if m is None or m.sum() < 6:
            continue
        alpha = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 0.65)
        ys, xs = np.where(m > 0)
        x0, y0 = max(0, int(xs.min()) - 4), max(0, int(ys.min()) - 4)
        x1, y1 = min(W, int(xs.max()) + 5), min(H, int(ys.max()) + 5)
        a = alpha[y0:y1, x0:x1]
        rgb = src[y0:y1, x0:x1]
        sprites.append(dict(el=el, name=name, alpha=a, premult=rgb * a[:, :, None],
                            sx0=x0, sy0=y0, mx=float(xs.mean()), my=float(ys.mean())))
    return clean, sprites, occ


def sprite_motion(el, t, dur, W, H, sp):
    """返回 (A, pivot, tx, ty)：dst = A·(src−pivot) + pivot + (tx,ty)，严格刚体（可含均匀缩放）"""
    typ = el['type']
    if typ == 'car':
        # 原图车辆：沿原车道缓行，透视缩放按车道宽度公式同步（均匀缩放，非拉伸）
        x0, y0 = el['x'], el['y']
        y_t = y0 + el.get('sign', -1) * el.get('v', 0.005) * t
        x_t = el.get('lane_ref', x0) + (y_t - el.get('anchor_y', y0)) * el.get('lane_slope', 0.0)
        # src_x/src_y：sprite 在原图里的真实中心；车可以据此从原位挪到车道中线上再行驶
        sx = el.get('src_x', x0); sy = el.get('src_y', y0)
        dx, dy = (x_t - sx) * W, (y_t - sy) * H
        def _w(y):
            return 10 + 44 * (max(0.0, y - 0.36) / 0.60) ** 1.15
        s = _w(y_t) / max(1e-6, _w(y0))
        piv = el.get('pivot_px') or [sp['mx'], sp['sy0'] + sp['alpha'].shape[0] - 1]
        return np.array([[s, 0], [0, s]], np.float32), np.array(piv, np.float32), dx, dy
    if typ == 'cloud':
        drift = el.get('drift', 10.0)
        dx = drift * (t / dur - el.get('start', 0.35))
        dy = el.get('bob', 0.0) * math.sin(2 * math.pi * t / el.get('period', 8.0) + el.get('phase', 0.0))
        return np.eye(2, dtype=np.float32), np.array([sp['mx'], sp['my']], np.float32), dx, dy
    if typ == 'bird':
        f, ph = el.get('freq', 0.42), el.get('phase', 0.0)
        dx = el.get('drift', 26.0) * (t / dur) + math.sin(2 * math.pi * f * t + ph) * el.get('sway', 1.2)
        dy = el.get('bob', 1.6) * math.sin(2 * math.pi * f * 0.73 * t + ph * 0.6)
        ang = math.radians(el.get('deg', 2.6)) * math.sin(2 * math.pi * f * t + ph)
        c, s = math.cos(ang), math.sin(ang)
        return np.array([[c, -s], [s, c]], np.float32), np.array([sp['mx'], sp['my']], np.float32), dx, dy
    # fabric / foliage / hair：绕固定点刚体小角度摆动
    period, ph = el.get('period', 2.6), el.get('phase', 0.0)
    ang = math.radians(el.get('deg', 1.5)) * math.sin(2 * math.pi * t / period + ph)
    c, s = math.cos(ang), math.sin(ang)
    tx = el.get('sway_x', 0.0) * math.sin(2 * math.pi * t / period + ph + 0.9)
    ty = el.get('sway_y', 0.0) * math.sin(2 * math.pi * t / period + ph + 1.7)
    piv = el.get('pivot_px')
    pivot = np.array(piv if piv else [sp['mx'], sp['my']], np.float32)
    return np.array([[c, -s], [s, c]], np.float32), pivot, tx, ty


def compose_sprite(dst, sp, A, pivot, tx, ty):
    H, W = dst.shape[:2]
    sx0, sy0 = sp['sx0'], sp['sy0']
    h, w = sp['alpha'].shape
    b = pivot - A @ pivot + np.array([tx, ty], np.float32)
    corners = np.array([[sx0, sy0], [sx0 + w, sy0], [sx0, sy0 + h], [sx0 + w, sy0 + h]], np.float32)
    dc = corners @ A.T + b
    dx0, dy0 = int(math.floor(dc[:, 0].min())) - 2, int(math.floor(dc[:, 1].min())) - 2
    dx1, dy1 = int(math.ceil(dc[:, 0].max())) + 3, int(math.ceil(dc[:, 1].max())) + 3
    dx0, dy0, dx1, dy1 = max(0, dx0), max(0, dy0), min(W, dx1), min(H, dy1)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    t0 = A @ np.array([sx0, sy0], np.float32) + b - np.array([dx0, dy0], np.float32)
    M = np.array([[A[0, 0], A[0, 1], t0[0]],
                  [A[1, 0], A[1, 1], t0[1]]], np.float32)
    sz = (dx1 - dx0, dy1 - dy0)
    rgb = cv2.warpAffine(sp['premult'], M, sz, cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    a = cv2.warpAffine(sp['alpha'], M, sz, cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    reg = dst[dy0:dy1, dx0:dx1]
    dst[dy0:dy1, dx0:dx1] = reg * (1 - a[:, :, None]) + rgb


def load_cues(frame, dur):
    """读取镜头排程与音频节拍；没有音乐数据时优雅退化为默认镜头。"""
    shots = json.load(open(SHOTS_PATH)) if os.path.isfile(SHOTS_PATH) else []
    feat = json.load(open(FEATURES_PATH)) if os.path.isfile(FEATURES_PATH) else {}
    shot = next((s for s in shots if s.get('p') == frame), None)
    cues = dict(beats=[], z0=None, z1=None, c0=[0.5, 0.5], c1=[0.5, 0.5], energy=0.5, bpm=feat.get('bpm', 86.5))
    if shot:
        t0, t1 = shot['t0'], shot['t1']
        cues['z0'], cues['z1'] = shot['z'][0], shot['z'][1]
        cues['c0'], cues['c1'] = shot['c'][0], shot['c'][1]
        cues['beats'] = [b - t0 for b in feat.get('beat_times', []) if 0 <= b - t0 <= dur + 0.5]
        rms = np.array(feat.get('rms', []), np.float32)
        if len(rms):
            bs = feat.get('bin_seconds', 2.0)
            i0, i1 = int(t0 / bs), max(int(t0 / bs) + 1, int(math.ceil(t1 / bs)))
            cues['energy'] = float(rms[i0:i1].mean() / max(1e-6, rms.max()))
    return cues


def build_camera(anchors, dur, W, H):
    cam = dict(z0=1.0, z1=1.0, c0=[0.5, 0.5], c1=[0.5, 0.5],
               beats=[], beat_amp=None, beat_attack=0.12, beat_tau=0.34, energy=0.0)
    if anchors.get('music', True) and anchors.get('frame'):
        cam.update(load_cues(anchors['frame'], dur))
    cam.update({k: v for k, v in anchors.get('camera', {}).items()})
    if cam.get('z0') is None:
        cam['z0'] = cam['z1'] = 1.0
    if cam.get('beat_amp') is None:
        cam['beat_amp'] = 0.006 + 0.012 * min(1.0, cam.get('energy', 0.5) / 0.75)
    return cam


def camera_at(t, dur, cam, W, H):
    u = min(1.0, max(0.0, t / dur))
    e = u * u * (3 - 2 * u)
    z = cam['z0'] + (cam['z1'] - cam['z0']) * e
    cxn = cam['c0'][0] + (cam['c1'][0] - cam['c0'][0]) * e
    cyn = cam['c0'][1] + (cam['c1'][1] - cam['c0'][1]) * e
    env = 0.0
    for b in cam['beats']:
        x = t - b
        if x < 0:
            continue
        if x < cam['beat_attack']:
            xx = x / cam['beat_attack']
            a = xx * xx * (3 - 2 * xx)
        else:
            a = math.exp(-(x - cam['beat_attack']) / cam['beat_tau'])
        env = max(env, a)
    z *= 1 + cam['beat_amp'] * env
    cx, cy = cxn * W, cyn * H
    hw, hh = W / (2 * z), H / (2 * z)
    cx = min(max(cx, hw), W - hw)
    cy = min(max(cy, hh), H - hh)
    return float(z), float(cx), float(cy), float(env)


def render_scene(still, anchors, out, dur=5.0, W=720, H=1280, fps=30, crf=18):
    t0 = time.time()
    key = os.path.splitext(os.path.basename(still))[0] + '_' + str(W) + 'x' + str(H)
    src = cv2.cvtColor(cv2.resize(cv2.imread(still), (W, H), interpolation=cv2.INTER_AREA),
                       cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    clean, sprites, occ = prepare_scene(anchors, src, key, still, W, H)
    cam = build_camera(anchors, dur, W, H)

    rng = np.random.default_rng(anchors.get('seed', 32))
    grain = rng.uniform(1 - 0.05 * anchors.get('grain', 1.0), 1 + 0.05 * anchors.get('grain', 1.0),
                        (H, W, 1)).astype(np.float32)
    motes = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(0.6, 1.25),
              rng.uniform(4, 12), rng.uniform(4, 10), rng.uniform(0, 6.28), rng.uniform(0.05, 0.13))
             for _ in range(anchors.get('motes', 0))]

    light_spots = [(s['box'], s.get('strength', 0.16), s.get('period', 4.0), s.get('phase', 0.0))
                   for s in anchors.get('light_spots', [])]
    # 稀疏随机窗灯：只在原图窗格候选里挑 2-3 个开/关（与旧管线同一随机逻辑）
    wins = anchors.get('window_lights', [])
    events = {}
    if wins:
        sel = list(rng.choice(len(wins), size=min(3, len(wins)), replace=False))
        times = sorted([0.7 + i * 1.55 + rng.uniform(0, 0.35) for i in range(len(sel))])
        modes = ['on', 'off', 'off'][:len(sel)]
        rng.shuffle(modes)
        events = {int(idx): dict(t=round(tm, 2), mode=md) for idx, tm, md in zip(sel, times, modes)}
        print('随机窗灯:', events)
    light_masks = []
    for lb, _, _, _ in light_spots:
        x0, y0, x1, y1 = [int(round(v * (W if k % 2 == 0 else H))) for k, v in enumerate(lb)]
        g = np.zeros((H, W), np.float32)
        gy, gx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        rx, ry = max(1, (x1 - x0) / 2), max(1, (y1 - y0) / 2)
        g[y0:y1, x0:x1] = np.clip(1 - np.sqrt(((gx - (x0 + x1) / 2) / rx) ** 2 +
                                             ((gy - (y0 + y1) / 2) / ry) ** 2), 0, 1) ** 1.6
        light_masks.append(g)

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    hp = anchors.get('horizon_glow')
    glow_gain = anchors.get('glow_gain', 1.0)
    N = int(round(fps * dur))
    cmd = [FF, '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps),
           '-i', '-', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', str(crf), '-preset', 'medium', out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    zs = []
    for n in range(N):
        t = n / fps
        scene = clean.copy()

        # 原图光带呼吸（场景坐标）
        pulse = 0.5 + 0.5 * math.sin(2 * math.pi * t / dur)
        if hp and glow_gain > 0:
            for y in range(int(hp[0] * H), int(hp[1] * H)):
                uu = (y - hp[0] * H) / max(1, (hp[1] - hp[0]) * H)
                w = max(0.0, math.sin(uu * math.pi)) ** 1.5 * (0.09 + 0.20 * pulse) * glow_gain
                scene[y] = 1 - (1 - scene[y]) * (1 - np.array([1.0, 0.48, 0.24], np.float32) * w)
        for by, bh, bx0, bx1 in anchors.get('road_bands', []):
            for y in range(int(H * by), int(H * (by + bh))):
                uu = (y - H * by) / (H * bh)
                w = max(0.0, math.sin(uu * math.pi)) * (0.05 + 0.11 * pulse)
                scene[y, int(W * bx0):int(W * bx1)] = 1 - (
                    1 - scene[y, int(W * bx0):int(W * bx1)]) * (1 - np.array([0.96, 0.64, 0.38], np.float32) * w)

        # 原图光斑呼吸（场景坐标）
        for lm, (_, strength, period, phase) in zip(light_masks, light_spots):
            w = strength * (0.5 + 0.5 * math.sin(2 * math.pi * t / period + phase)) * lm[:, :, None]
            scene[:] = 1 - (1 - scene) * (1 - np.array([1.0, 0.78, 0.48], np.float32) * w)

        # 稀疏窗灯开/关（场景坐标，随镜头一起走）
        for idx, ev in events.items():
            wl = wins[idx]
            st = min(1.0, max(0.0, (t - ev['t']) / 0.55))
            if st > 0.001:
                wx, wy = int(wl['x'] * W), int(wl['y'] * H)
                wx1, wy1 = min(W, wx + max(1, int(wl['w'] * W))), min(H, wy + max(1, int(wl['h'] * H)))
                if ev['mode'] == 'on':
                    patch = np.full((wy1 - wy, wx1 - wx, 3), 1, np.float32) * np.array([1.0, 0.82, 0.46], np.float32)
                    screen_patch(scene, patch, wx, wy, 0.36 * st, W, H)
                else:
                    scene[wy:wy1, wx:wx1] *= (1 - 0.34 * st)

        # 烟囱白烟（场景坐标，只在原图有烟囱时）
        smk = anchors.get('chimney')
        if smk:
            sx, sy = smk[0] * W, smk[1] * H
            for i in range(7):
                p = (t / 4.0 + i / 7.0) % 1
                px = sx + p * 26 + math.sin(p * 4 + i) * 3
                py = sy - p * 44
                r = 2.5 + p * 9.0
                a = 0.44 * (1 - p) ** 1.15 * min(1.0, p / 0.10)
                g = rz(GLOW_SMOKE, max(6, int(r * 5.2)))
                screen_patch(scene, g * 0.95, px - g.shape[1] / 2, py - g.shape[0] / 2, a, W, H)

        # 全部元素：场景坐标内刚体运动
        for sp in sprites:
            A, pivot, tx, ty = sprite_motion(sp['el'], t, dur, W, H, sp)
            compose_sprite(scene, sp, A, pivot, tx, ty)
        if occ.any():
            scene[occ > 0] = src[occ > 0]

        # 镜头（相似变换，音乐节拍呼吸）
        z, cx, cy, env = camera_at(t, dur, cam, W, H)
        zs.append(z)
        mx = (cx + (xx - W / 2) / z).astype(np.float32)
        my = (cy + (yy - H / 2) / z).astype(np.float32)
        arr = cv2.remap(scene, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

        # 浮尘（屏幕坐标）
        for mx0, my0, r, vy0, a0, ph, al in motes:
            yy2 = ((my0 - t * vy0) % H + H) % H
            xx2 = mx0 + math.sin(t * 0.45 + ph) * a0
            dot(arr, xx2, yy2, r, (244, 224, 188), al, W, H)

        # 静止纸纹（屏幕坐标）
        low, high = arr * 2 * grain, 1 - 2 * (1 - arr) * (1 - grain)
        arr = arr * 0.95 + np.where(arr < 0.5, low, high) * 0.05
        proc.stdin.write((np.clip(arr, 0, 1) * 255).astype(np.uint8).tobytes())

    proc.stdin.close()
    proc.wait()
    print('rendered', out, round(os.path.getsize(out) / 1024 / 1024, 2), 'MB',
          f'{time.time()-t0:.1f}s', '| sprites', len(sprites), '| z', round(min(zs), 3), '-', round(max(zs), 3),
          '| beats', len(cam['beats']), '| beat_amp', round(cam['beat_amp'], 4))
    return out


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--still', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--anchors', default='breath_anchors.json')
    ap.add_argument('--shots', default=None, help='镜头排程 shots.json（缺省用 handoff/audio/shots.json）')
    ap.add_argument('--features', default=None, help='音频特征 features.json（缺省用 handoff/features.json）')
    ap.add_argument('--dur', type=float, default=5.0)
    ap.add_argument('--w', type=int, default=720)
    ap.add_argument('--h', type=int, default=1280)
    ap.add_argument('--crf', type=int, default=18)
    a = ap.parse_args()
    if a.shots:
        SHOTS_PATH = a.shots
    if a.features:
        FEATURES_PATH = a.features
    anchors = json.load(open(a.anchors))
    stem = os.path.splitext(os.path.basename(a.still))[0]
    if stem in anchors and isinstance(anchors[stem], dict):
        anchors = anchors[stem]
    render_scene(a.still, anchors, a.out, a.dur, a.w, a.h, crf=a.crf)
