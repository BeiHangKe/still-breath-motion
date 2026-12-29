"""
《水泥季节》静帧「呼吸感」动效管线
====================================
原则：只精确接替原图已有的东西，绝不新增原图没有的物体。
用法：
  python3 breath_pipeline.py --still assets/stills/F01.jpg --out F01_呼吸感.mp4 --anchors breath_anchors.json
输出：竖版 9:16、30fps、默认 5 秒的 H.264 样片。
"""
import argparse, cv2, numpy as np, json, math, subprocess, os, time, shutil
from PIL import Image


def _find_ffmpeg():
    """自动定位 ffmpeg：优先 imageio-ffmpeg 自带二进制，其次系统 PATH。"""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    return shutil.which('ffmpeg') or 'ffmpeg'


FF = _find_ffmpeg()
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.breath_cache')


def estimate_depth(src, W, H, cache_key):
    """Depth Anything V2 Small（CPU）：近处建筑值大、远景/天空接近 0"""
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, cache_key + '.npy')
    if os.path.exists(p):
        return np.load(p)
    import torch
    from transformers import AutoImageProcessor, DepthAnythingForDepthEstimation
    name = 'depth-anything/Depth-Anything-V2-Small-hf'
    proc = AutoImageProcessor.from_pretrained(name)
    model = DepthAnythingForDepthEstimation.from_pretrained(name).eval()
    im = Image.open(src).convert('RGB')
    with torch.no_grad():
        d = model(**proc(images=im, return_tensors='pt')).predicted_depth.squeeze().numpy()
    d = (d - d.min()) / max(1e-6, d.max() - d.min())
    d = cv2.resize(d, (W, H), interpolation=cv2.INTER_CUBIC).astype(np.float32)
    # 前景深度向外膨胀 2px + 平滑位移场：
    # 让硬边两侧采用接近的位移，避免建筑白边/烟囱/人物轮廓被 remap 拉出尖刺和重影
    d = cv2.dilate(d, np.ones((5, 5), np.uint8))
    d = cv2.GaussianBlur(d, (0, 0), 6.0)
    np.save(p, d)
    return d


def flat_depth_by_color(src, d, W, H, cache_key, blur=12.0):
    """剪纸色块级深度平坦化：同一色块内深度取中位数，块内绝不被拉变形；
    再对位移场做强平滑，使建筑斜边保持刚体直线、相邻建筑接缝不撕裂。"""
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, cache_key + f'_flat{int(blur)}.npy')
    if os.path.exists(p):
        return np.load(p)
    from skimage.segmentation import slic
    lab = cv2.cvtColor((src * 255).astype(np.uint8), cv2.COLOR_RGB2LAB)
    seg = slic(lab, n_segments=1200, compactness=14, sigma=1.0, start_label=0)
    sums = np.bincount(seg.ravel(), weights=d.ravel())
    cnts = np.bincount(seg.ravel())
    flat = (sums / np.maximum(cnts, 1))[seg]
    flat = cv2.GaussianBlur(flat, (0, 0), blur)
    np.save(p, flat)
    return flat


def soft_box(W, H, box, feather=18):
    """归一化矩形羽化掩码，用于锁定人物区域 / 限定头发摆动范围"""
    x0, y0, x1, y1 = [int(round(v * (W if i % 2 == 0 else H))) for i, v in enumerate(box)]
    m = np.zeros((H, W), np.uint8)
    cv2.rectangle(m, (x0, y0), (x1, y1), 255, -1)
    return cv2.GaussianBlur(m, (0, 0), feather).astype(np.float32) / 255


def rigid_depth_levels(d, levels=(0.02, 0.16, 0.42, 0.80), trans=7.0):
    """把连续深度量化为 4 个离散层级：层内深度严格常数 → 均匀缩放即刚体，
    建筑斜边绝不拉弯、地面不起波纹；层间只留窄羽化带过渡，保留近/中/远层次。"""
    idx = np.searchsorted(np.array(levels, np.float32), d, side='right')
    q = np.array(list(levels) + [levels[-1]], np.float32)[idx]
    return cv2.GaussianBlur(q, (0, 0), trans).astype(np.float32)


# 可动元素运动配方库：全部为刚体运动（平移 / 绕固定点旋转），禁止拉伸压缩
MOTION_RECIPES = {
    'bird':    dict(freq=0.42, drift=28.0, bob=2.2, phase_step=1.73),
    'fabric':  dict(freq=0.38, deg=1.5,    phase_step=1.91),
    'foliage': dict(freq=0.30, deg=1.2,    phase_step=1.37),
}


def build_element_states(elements, src, W, H):
    """按元素类型生成颜色掩码与旋转锚点；不使用渐变权重，保证元素整体刚体运动"""
    hsv = cv2.cvtColor((src * 255).astype(np.uint8), cv2.COLOR_RGB2HSV)
    gray = cv2.cvtColor((src * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    states = []
    for i, el in enumerate(elements):
        typ, box = el['type'], el['box']
        r = MOTION_RECIPES.get(typ, MOTION_RECIPES['foliage'])
        m = soft_box(W, H, box, feather=el.get('feather', 3))
        Hc, Sc, Vc = hsv[:, :, 0].astype(np.float32), hsv[:, :, 1], hsv[:, :, 2]
        if typ == 'bird':
            # 覆盖完整 V 形（含灰边），再膨胀 1px，保证整只鸟被抠出而非只抓亮芯
            raw = np.clip((gray - 0.64) / 0.10, 0, 1) * np.clip((110 - Sc) / 40, 0, 1)
            col = cv2.dilate((raw > 0.35).astype(np.float32), np.ones((3, 3), np.uint8))
        elif typ == 'fabric':
            raw = np.clip((Vc - 160) / 45, 0, 1) * np.clip((120 - Sc) / 45, 0, 1)
            col = cv2.GaussianBlur((raw > 0.50).astype(np.float32), (0, 0), 0.8)
        else:
            if el.get('hue') == 'orange':
                raw = np.clip(1 - np.abs(Hc - 14) / 16, 0, 1) * np.clip((Sc - 110) / 70, 0, 1)
            else:
                raw = np.clip((Hc - 30) / 12, 0, 1) * np.clip((88 - Hc) / 15, 0, 1) * np.clip((Sc - 45) / 55, 0, 1)
            col = cv2.GaussianBlur((raw > 0.45).astype(np.float32), (0, 0), 0.8)
        x0, y0, x1, y1 = [int(round(v * (W if k % 2 == 0 else H))) for k, v in enumerate(box)]
        anc = el.get('anchor', 'top' if typ == 'fabric' else 'bottom')
        if anc == 'top':
            ax, ay = (x0 + x1) / 2, y0
        elif anc == 'bottom':
            ax, ay = (x0 + x1) / 2, y1
        elif anc == 'left':
            ax, ay = x0, (y0 + y1) / 2
        else:
            ax, ay = x1, (y0 + y1) / 2
        wm = (m * col)[:, :, None]
        states.append(dict(el=el, r=r, phase=el.get('phase', i * r['phase_step']), wm=wm,
                           box_px=(x0, y0, x1, y1), anchor_px=(ax, ay)))
    return states


def apply_elements(arr, states, t, dur, W, H, yy, xx):
    """抠出元素 sprite → 擦除原位置 → 刚体贴回新位置；鸟真正飞走，布幔/灌木刚体摆动"""
    if not states:
        return arr
    for st in states:
        el, r, wm = st['el'], st['r'], st['wm']
        typ = el['type']
        f = el.get('freq', r['freq'])
        ph = st['phase'] + 2 * math.pi * f * t
        x0, y0, x1, y1 = st['box_px']
        ax, ay = st['anchor_px']
        if typ == 'bird':
            # 整只鸟刚体平移：5 秒清晰可辨的水平漂移 + 轻微起伏
            dx = el.get('drift', r['drift']) * (t / dur) + math.sin(ph) * 1.6
            dy = el.get('bob', r['bob']) * math.sin(ph * 0.6)
            pad = max(10, int(math.ceil(abs(dx) + abs(dy))) + 10)
        elif typ == 'fabric':
            # 布幔整体刚体轻摆位移（3px 内），位移小 → 原位擦除无缝隙
            amp = el.get('amp_px', 3.0)
            dx = amp * math.sin(ph)
            dy = amp * 0.3 * math.sin(ph + 0.7)
            pad = max(8, int(math.ceil(abs(dx) + abs(dy))) + 8)
        else:
            # 绕固定端刚体旋转：所有像素按同一旋转矩阵移动，形状/直线严格保持
            deg = el.get('deg', r['deg'])
            th = math.radians(deg) * math.sin(ph)
            c, s = math.cos(th) - 1.0, math.sin(th)
            dx = (xx - ax) * c - (yy - ay) * s
            dy = (xx - ax) * s + (yy - ay) * c
            arm = math.hypot(x1 - x0, y1 - y0)
            pad = int(math.ceil(arm * abs(math.sin(th)))) + 10
        rx0, ry0, rx1, ry1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
        if rx1 <= rx0 or ry1 <= ry0:
            continue
        m = wm[ry0:ry1, rx0:rx1, 0]
        patch = arr[ry0:ry1, rx0:rx1]
        # 1) 擦除元素原位置（局部 inpaint 还原背景）
        mi = cv2.dilate((m > 0.12).astype(np.uint8) * 255, np.ones((3, 3), np.uint8))
        bg = cv2.inpaint((patch * 255).astype(np.uint8), mi, 3, cv2.INPAINT_TELEA).astype(np.float32) / 255
        # 2) 按逆变换采样 sprite 与新掩码（严格刚体，无拉伸压缩）
        dx_roi = dx[ry0:ry1, rx0:rx1] if isinstance(dx, np.ndarray) else dx
        dy_roi = dy[ry0:ry1, rx0:rx1] if isinstance(dy, np.ndarray) else dy
        mx = (xx[ry0:ry1, rx0:rx1] - rx0 - dx_roi).astype(np.float32)
        my = (yy[ry0:ry1, rx0:rx1] - ry0 - dy_roi).astype(np.float32)
        sprite = cv2.remap(patch, mx, my, cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        m_new = cv2.remap(m, mx, my, cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        # 3) 贴回新位置
        arr[ry0:ry1, rx0:rx1] = bg * (1 - m_new[:, :, None]) + sprite * m_new[:, :, None]
    return arr


def clean_sky_mask(depth_band, W, H, erode=9):
    """只取与带顶相连的大块天空，再腐蚀羽化，绝不误碰建筑/人物"""
    raw = (depth_band < 0.025).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(raw, 8)
    keep = np.zeros_like(raw)
    for l in np.unique(lab[0, :]):
        if l == 0:
            continue
        if stats[l, cv2.CC_STAT_AREA] > 0.008 * W * H:
            keep[lab == l] = 1
    k = max(3, int(erode) | 1)
    keep = cv2.erode(keep, np.ones((k, k), np.uint8))
    return cv2.GaussianBlur(keep, (0, 0), 2.0).astype(np.float32)


def make_glow(rgb):
    s = 64
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    a = np.clip(1 - np.sqrt((xx - s / 2) ** 2 + (yy - s / 2) ** 2) / (s / 2), 0, 1) ** 2.1
    return np.stack([rgb[c] / 255 * a for c in range(3)], 2)


GLOW_WARM = make_glow((255, 215, 145))
GLOW_HEAD = make_glow((255, 232, 170))
GLOW_RED = make_glow((245, 110, 80))
GLOW_SMOKE = make_glow((242, 232, 214))


def rz(g, size):
    return np.array(Image.fromarray((np.clip(g, 0, 1) * 255).astype(np.uint8)).resize((size, size), Image.BILINEAR), np.float32) / 255


def screen_patch(arr, patch, x, y, gain=1.0, W=720, H=1280):
    x, y = int(round(x)), int(round(y))
    ph, pw = patch.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + pw), min(H, y + ph)
    if x1 <= x0 or y1 <= y0:
        return
    p = patch[y0 - y:y1 - y, x0 - x:x1 - x] * gain
    reg = arr[y0:y1, x0:x1]
    reg[:] = 1 - (1 - reg) * (1 - p)


def dot(arr, x, y, r, rgb, a, W, H):
    ri = max(1, int(math.ceil(r)))
    xa, ya = max(0, int(x - ri)), max(0, int(y - ri))
    xb, yb = min(W, int(x + ri + 1)), min(H, int(y + ri + 1))
    if xb <= xa or yb <= ya:
        return
    yy, xx = np.mgrid[ya:yb, xa:xb].astype(np.float32)
    m = np.clip(1 - np.sqrt((xx - x) ** 2 + (yy - y) ** 2) / (r + 0.5), 0, 1) * a
    reg = arr[ya:yb, xa:xb]
    for c in range(3):
        reg[:, :, c] = 1 - (1 - reg[:, :, c]) * (1 - (rgb[c] / 255) * m)


def rect(arr, x, y, w, h, rgb, a=1.0, W=720, H=1280):
    x0, y0 = max(0, int(round(x))), max(0, int(round(y)))
    x1, y1 = min(W, int(round(x + w))), min(H, int(round(y + h)))
    if x1 <= x0 or y1 <= y0:
        return
    reg = arr[y0:y1, x0:x1]
    reg[:] = reg * (1 - a) + np.array(rgb, np.float32) / 255 * a


def cast_shadow(arr, xn, yn, w, h, W, H, strength=0.55):
    """车底紧贴地面的压暗影：接触影坐实车底，长影朝镜头方向略偏左渐隐"""
    x, y = xn * W, yn * H
    by = y + h * 0.46
    length = h * 1.50
    skew = w * 0.08
    bx0, bx1 = x - w * 0.50, x + w * 0.50
    tx0, tx1 = x - skew - w * 0.42, x - skew + w * 0.42
    ty = by + length
    pad = max(6, int(w * 0.35))
    rx0, ry0 = max(0, int(min(bx0, tx0) - pad)), max(0, int(by - pad))
    rx1, ry1 = min(W, int(max(bx1, tx1) + pad)), min(H, int(ty + pad))
    if rx1 <= rx0 or ry1 <= ry0:
        return
    m = np.zeros((ry1 - ry0, rx1 - rx0), np.float32)
    pts = np.array([[(bx0 - rx0, by - ry0), (bx1 - rx0, by - ry0),
                     (tx1 - rx0, ty - ry0), (tx0 - rx0, ty - ry0)]], np.int32)
    cv2.fillPoly(m, pts, 1.0)
    gy = np.arange(ry0, ry1, dtype=np.float32)
    fade = np.clip(1.0 - (gy - by) / max(1.0, length), 0.10, 1.0) ** 1.2
    m *= fade[:, None]
    m = cv2.GaussianBlur(m, (0, 0), max(1.0, w * 0.07))
    cx0, cx1 = max(0, int(x - w * 0.54)), min(W, int(x + w * 0.54))
    cy0, cy1 = max(0, int(y + h * 0.42)), min(H, int(y + h * 0.72))
    if cx1 > cx0 and cy1 > cy0:
        m[cy0 - ry0:cy1 - ry0, cx0 - rx0:cx1 - rx0] = np.maximum(
            m[cy0 - ry0:cy1 - ry0, cx0 - rx0:cx1 - rx0], 0.82)
    arr[ry0:ry1, rx0:rx1] *= (1 - strength * m[:, :, None])


def draw_replaced_car(arr, car, W, H, ROAD_Y0=0.36):
    """按原图车的精确坐标/尺寸画回动态版本（先擦除原静止车，再接替）"""
    xn, yn = car['x'], car['y']
    x, y = xn * W, yn * H
    w = car.get('w') or (10 + 44 * (max(0.0, yn - ROAD_Y0) / 0.60) ** 1.15)
    h = car.get('h') or w * 0.60
    oncoming = car.get('oncoming', False)
    color = car.get('color', [44, 38, 36])
    cast_shadow(arr, xn, yn, w, h, W, H, car.get('shadow', 0.55))
    g = rz(GLOW_WARM if oncoming else GLOW_RED, max(8, int(w * 1.1)))
    screen_patch(arr, g * 0.10, x - g.shape[1] / 2, y + h * 0.48, 0.10, W, H)
    rect(arr, x - w / 2, y - h / 2, w, h, color, 0.96, W, H)
    rect(arr, x - w * 0.38, y - h * 0.52, w * 0.76, h * 0.32,
         (104, 66, 56) if not oncoming else (74, 96, 96), 0.92, W, H)
    rect(arr, x - w * 0.30, y - h * 0.40, w * 0.60, h * 0.16, (152, 168, 162), 0.45, W, H)
    rect(arr, x - w * 0.50, y + h * 0.36, w, h * 0.14, (18, 20, 20), 0.55, W, H)
    lrgb = (255, 230, 168) if oncoming else (255, 176, 96)
    lg = GLOW_HEAD if oncoming else GLOW_RED
    for side in (-1, 1):
        lx, ly = x + side * w * 0.33, y + h * 0.28
        lr = max(1.0, w * 0.085)
        rect(arr, lx - lr * 0.7, ly - lr * 0.5, lr * 1.4, lr, lrgb, 0.95, W, H)
        g = rz(lg, max(6, int(lr * 8)))
        screen_patch(arr, g * 0.85, lx - g.shape[1] / 2, ly - g.shape[0] / 2,
                     0.45 + 0.25 * min(1, yn / 0.5), W, H)


def render(still, anchors, out, dur=5.0, amp=0.28, W=720, H=1280, fps=30, crf=18):
    t0 = time.time()
    key = os.path.splitext(os.path.basename(still))[0] + '_' + str(W) + 'x' + str(H)
    depth = estimate_depth(still, W, H, key)
    src = cv2.cvtColor(cv2.resize(cv2.imread(still), (W, H), interpolation=cv2.INTER_AREA),
                       cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    # 色块级平坦化 + 离散层级量化：层内深度严格常数 → 均匀缩放（刚体），
    # 建筑斜边与地面绝不拉弯起波纹；层间窄羽化保留近/中/远层次
    d_eff = flat_depth_by_color(src, depth, W, H, key,
                                blur=anchors.get('depth_smooth', 12.0))
    if anchors.get('rigid_levels', True):
        d_eff = rigid_depth_levels(d_eff,
                                   levels=tuple(anchors.get('depth_levels', [0.02, 0.16, 0.42, 0.80])),
                                   trans=anchors.get('level_trans', 7.0))
    d_eff = np.clip(d_eff, 0, 1) ** 0.82
    base = src.copy()

    # 1) 擦除原图已有的静止可动元素（羽化椭圆，避免硬矩形痕迹）
    erase = anchors.get('erase_boxes', [])
    if erase:
        mask = np.zeros((H, W), np.uint8)
        for x0, y0, x1, y1 in erase:
            ecx, ecy = int((x0 + x1) / 2 * W), int((y0 + y1) / 2 * H)
            rx, ry = max(2, int((x1 - x0) / 2 * W)), max(2, int((y1 - y0) / 2 * H))
            cv2.ellipse(mask, (ecx, ecy), (rx, ry), 0, 0, 360, 255, -1)
        mask = cv2.GaussianBlur(mask, (0, 0), 2.0)
        base = cv2.inpaint(cv2.cvtColor((base * 255).astype(np.uint8), cv2.COLOR_RGB2BGR),
                           mask, 4, cv2.INPAINT_TELEA)
        base = cv2.cvtColor(base, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    # 不做矩形压暗：车精确接替原位时，原图车灯反射光晕正好与新灯对应，保留更自然

    non_sky = (depth >= 0.022).astype(np.float32)
    rng = np.random.default_rng(anchors.get('seed', 31))
    grain = rng.uniform(1 - 0.05 * anchors.get('grain', 1.0),
                        1 + 0.05 * anchors.get('grain', 1.0), (H, W, 1)).astype(np.float32)
    motes = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(0.6, 1.3),
              rng.uniform(5, 14), rng.uniform(4, 11), rng.uniform(0, 6.28), rng.uniform(0.05, 0.14))
             for _ in range(anchors.get('motes', 0))]

    # 锐利云带：整片天空原像素平移，无残差叠加
    cb = anchors.get('cloud_band')
    if cb:
        y_c0, y_c1 = int(H * cb[0]), int(H * cb[1])
        sky_band = base[y_c0:y_c1].copy()
        fe = int(H * 0.018)
        vf = np.ones(y_c1 - y_c0, np.float32)
        vf[:fe] = np.linspace(0, 1, fe)
        vf[-fe:] = np.linspace(1, 0, fe)
        sky_w = (vf[:, None] * clean_sky_mask(depth[y_c0:y_c1], W, H,
                                              erode=anchors.get('sky_erode', 9)))[:, :, None]

    # 稀疏随机窗灯：只在原图窗格候选里挑 2-3 个开/关
    wins = anchors.get('window_lights', [])
    events = {}
    if wins:
        sel = list(rng.choice(len(wins), size=min(3, len(wins)), replace=False))
        times = sorted([0.7 + i * 1.55 + rng.uniform(0, 0.35) for i in range(len(sel))])
        modes = ['on', 'off', 'off'][:len(sel)]
        rng.shuffle(modes)
        events = {int(idx): dict(t=round(tm, 2), mode=md) for idx, tm, md in zip(sel, times, modes)}
        print('随机窗灯:', events)

    cars = anchors.get('cars', [])
    car_y = [c['y'] for c in cars]
    ROAD_Y0 = anchors.get('road_y0', 0.36)
    hp = anchors.get('horizon_glow')

    cx, cy = W / 2.0, H / 2.0
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx0, dy0 = xx - cx, yy - cy

    # 人物锁定：衣服/身体不做深度推拉，只作为稳定锚点（避免衣摆被拉扯）
    pl = anchors.get('person_lock')
    hair_hm = None
    hs = anchors.get('hair_sway')
    if pl:
        pm = soft_box(W, H, pl, feather=anchors.get('person_feather', 22))
        d_eff = d_eff * (1 - pm) + 0.02 * pm
    if hs:
        hb = hs['box']
        hm = soft_box(W, H, hb, feather=hs.get('feather', 3))
        # 只作用在原图深色头发像素上，不带动背后的浅色建筑；整头刚体旋转，不变形
        g0 = cv2.cvtColor((src * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
        dark = np.clip((0.58 - g0) / 0.22, 0, 1)
        hair_hm = (hm * dark)[:, :, None]
        hair_ax = (hb[0] + hb[2]) / 2 * W
        hair_ay = (hb[1] + (hb[3] - hb[1]) * hs.get('root_frac', 0.18)) * H
        hair_deg = hs.get('deg', 2.0)
        hair_period = hs.get('period', 2.4)
    el_states = build_element_states(anchors.get('elements', []), src, W, H)

    # 原图光斑（路灯光晕、地面暖光、墙面反光）：柔和明暗呼吸
    light_spots = [(s['box'], s.get('strength', 0.16), s.get('period', 4.0), s.get('phase', 0.0))
                   for s in anchors.get('light_spots', [])]
    light_masks = []
    for lb, _, _, _ in light_spots:
        x0, y0, x1, y1 = [int(round(v * (W if k % 2 == 0 else H))) for k, v in enumerate(lb)]
        g = np.zeros((H, W), np.float32)
        gy, gx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        rx, ry = max(1, (x1-x0)/2), max(1, (y1-y0)/2)
        g[y0:y1, x0:x1] = np.clip(1 - np.sqrt(((gx-(x0+x1)/2)/rx)**2 + ((gy-(y0+y1)/2)/ry)**2), 0, 1) ** 1.6
        light_masks.append(g)

    N = int(round(fps * dur))

    cmd = [FF, '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps),
           '-i', '-', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', str(crf), '-preset', 'medium', out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    for n in range(N):
        t = n / fps
        u = t / dur
        prof = u * u * (3 - 2 * u)          # 单程缓推，不做来回呼吸
        if anchors.get('rigid_dolly', False):
            # 严格相似变换：全幅均匀缓推，直线永远保持直线，零畸变
            s = 1 + amp * prof
            arr = cv2.remap(base, (cx + dx0 / s).astype(np.float32), (cy + dy0 / s).astype(np.float32),
                            cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        else:
            s0 = 1 + amp * prof * d_eff
            d0 = cv2.remap(d_eff, (cx + dx0 / s0).astype(np.float32), (cy + dy0 / s0).astype(np.float32),
                           cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            s1 = 1 + amp * prof * d0
            arr = cv2.remap(base, (cx + dx0 / s1).astype(np.float32), (cy + dy0 / s1).astype(np.float32),
                            cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

        # 锐利云移
        if cb:
            drift = anchors.get('cloud_drift', 16)
            cdx = int(round(-drift * 0.375 + drift * (t / dur)))
            shifted = cv2.warpAffine(sky_band, np.float32([[1, 0, cdx], [0, 1, 0]]),
                                     (W, y_c1 - y_c0), flags=cv2.INTER_LINEAR,
                                     borderMode=cv2.BORDER_REPLICATE)
            arr[y_c0:y_c1] = arr[y_c0:y_c1] * (1 - sky_w) + shifted * sky_w

        # 原图光带呼吸（局部提亮，禁止整帧压暗）
        pulse = 0.5 + 0.5 * math.sin(t * 2 * math.pi / dur)
        if hp:
            for y in range(int(hp[0] * H), int(hp[1] * H)):
                uu = (y - hp[0] * H) / max(1, (hp[1] - hp[0]) * H)
                w = max(0.0, math.sin(uu * math.pi)) ** 1.5 * (0.09 + 0.20 * pulse)
                arr[y] = 1 - (1 - arr[y]) * (1 - np.array([1.0, 0.48, 0.24], np.float32) * w)
        for by, bh, bx0, bx1 in anchors.get('road_bands', []):
            for y in range(int(H * by), int(H * (by + bh))):
                uu = (y - H * by) / (H * bh)
                w = max(0.0, math.sin(uu * math.pi)) * (0.05 + 0.11 * pulse)
                arr[y, int(W * bx0):int(W * bx1)] = 1 - (
                    1 - arr[y, int(W * bx0):int(W * bx1)]) * (1 - np.array([0.96, 0.64, 0.38], np.float32) * w)

        # 稀疏窗灯
        for idx, ev in events.items():
            wl = wins[idx]
            st = min(1.0, max(0.0, (t - ev['t']) / 0.55))
            if st > 0.001:
                x, y = int(wl['x'] * W), int(wl['y'] * H)
                x1, y1 = min(W, x + max(1, int(wl['w'] * W))), min(H, y + max(1, int(wl['h'] * H)))
                if ev['mode'] == 'on':
                    patch = np.full((y1 - y, x1 - x, 3), 1, np.float32) * np.array([1.0, 0.82, 0.46], np.float32)
                    screen_patch(arr, patch, x, y, 0.36 * st, W, H)
                else:
                    arr[y:y1, x:x1] *= (1 - 0.34 * st)

        # 车辆：只接替 anchors 声明的原图车辆，严格按原车道、原速度
        for i, c in enumerate(cars):
            yn = car_y[i]
            v = c.get('v', 0.0052) * max(0.30, (yn - ROAD_Y0) / 0.45)
            car_y[i] = min(0.96, max(0.425, yn + c.get('sign', -1) * v / fps))
            cc = dict(c)
            cc['y'] = car_y[i]
            if c.get('lane_ref') is not None:
                cc['x'] = c['lane_ref'] + (car_y[i] - c['anchor_y']) * c.get('lane_slope', 0.0)
            draw_replaced_car(arr, cc, W, H, ROAD_Y0)

        # 烟囱白烟：只在原图有烟囱时
        sm = anchors.get('chimney')
        if sm:
            sx, sy = sm[0] * W, sm[1] * H
            for i in range(7):
                p = (t / 4.0 + i / 7.0) % 1
                px = sx + p * 26 + math.sin(p * 4 + i) * 3
                py = sy - p * 44
                r = 2.5 + p * 9.0
                a = 0.44 * (1 - p) ** 1.15 * min(1.0, p / 0.10)
                g = rz(GLOW_SMOKE, max(6, int(r * 5.2)))
                screen_patch(arr, g * 0.95, px - g.shape[1] / 2, py - g.shape[0] / 2, a, W, H)

        # 微尘
        for mx0, my0, r, vy0, a0, ph, al in motes:
            yy2 = ((my0 - t * vy0) % H + H) % H
            xx2 = mx0 + math.sin(t * 0.45 + ph) * a0
            dot(arr, xx2, yy2, r, (244, 224, 188), al, W, H)

        # 头发专属微摆：绕发根刚体小角度旋转，发丝不变形、衣服与身体完全不动
        if hair_hm is not None:
            th = math.radians(hair_deg) * math.sin(2 * math.pi * t / hair_period)
            c, s = math.cos(th) - 1.0, math.sin(th)
            hdx = (xx - hair_ax) * c - (yy - hair_ay) * s
            hdy = (xx - hair_ax) * s + (yy - hair_ay) * c
            hm0 = hair_hm[:, :, 0]
            arr = cv2.remap(arr, (xx - hdx * hm0).astype(np.float32),
                            (yy - hdy * hm0).astype(np.float32),
                            cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

        # 原图光斑呼吸（路灯光晕、地面暖光、墙面反光）
        for lm, (_, strength, period, phase) in zip(light_masks, light_spots):
            w = strength * (0.5 + 0.5 * math.sin(2 * math.pi * t / period + phase)) * lm[:, :, None]
            arr[:] = 1 - (1 - arr) * (1 - np.array([1.0, 0.78, 0.48], np.float32) * w)

        # 飞鸟 / 布幔 / 灌木：按各自配方独立频率、轨迹、速度运动
        arr = apply_elements(arr, el_states, t, dur, W, H, yy, xx)

        # 静止纸纹：锁定屏幕坐标系
        low, high = arr * 2 * grain, 1 - 2 * (1 - arr) * (1 - grain)
        arr = arr * 0.95 + np.where(arr < 0.5, low, high) * 0.05
        proc.stdin.write((np.clip(arr, 0, 1) * 255).astype(np.uint8).tobytes())

    proc.stdin.close()
    proc.wait()
    print('rendered', out, round(os.path.getsize(out) / 1024 / 1024, 2), 'MB',
          f'{time.time()-t0:.1f}s', '| 车', len(cars), '| 云', bool(cb), '| 窗灯', len(events),
          '| 烟', bool(sm), '| 元素', len(el_states), '| 光斑', len(light_masks))
    return out


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--still', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--anchors', default='{}', help='锚点 JSON 文件路径；缺省则只做深度推拉+纸纹')
    ap.add_argument('--dur', type=float, default=5.0)
    ap.add_argument('--amp', type=float, default=None, help='推拉幅度；缺省取锚点里的 amp 或 0.28')
    ap.add_argument('--w', type=int, default=720)
    ap.add_argument('--h', type=int, default=1280)
    ap.add_argument('--crf', type=int, default=18)
    a = ap.parse_args()
    anchors = json.load(open(a.anchors)) if a.anchors != '{}' else {}
    # 锚点表可按帧号分 key（如 F01/F02），自动取与静帧文件名对应的那一项
    stem = os.path.splitext(os.path.basename(a.still))[0]
    if stem in anchors and isinstance(anchors[stem], dict):
        anchors = anchors[stem]
    amp = a.amp if a.amp is not None else anchors.get('amp', 0.28)
    render(a.still, anchors, a.out, a.dur, amp, a.w, a.h, crf=a.crf)
