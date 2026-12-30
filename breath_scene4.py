"""
《水泥季节》分层呼吸感动效管线 v4
=================================
读取 build_layers.py 产出的独立 RGBA 图层，逐层驱动：
  L0 背景层       —— 镜头相似变换 + 极缓背景视差（±2.6px）
  L1 人物主体层   —— 严格静止、零局部位移，身体/衣服/墙影不变形
  L2 可动元素层   —— 户外发丝/布幔/落叶/云/鸟，绕锚点多缕错相刚体微摆（幅度 ×1.8）
  L3 光源层       —— 原图高光独立漂移呼吸（×1.7）+ 体积光束（×1.8）
  L4 浮尘层       —— 三层光尘 60–72 粒，经过光束时提亮闪烁
  L5 纸纹/字幕层  —— 屏幕坐标锁定，不随镜头移动

不新增物体，不使用逐像素位移场；全部运动均为各层刚体/相似变换。
用法与 breath_scene2.render_scene 完全一致，render_full.py 直接切换导入即可。
"""
import bisect, cv2, glob, json, math, os, subprocess, sys, time
import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import breath_scene2 as B
from breath_pipeline import FF, rz, screen_patch, dot, GLOW_WARM, GLOW_SMOKE

LAYERS = os.path.join(ROOT, 'layers')
W, H = 720, 1280
MOTION_GAIN = 0.90     # 可动元素摆幅倍率（壁纸级克制，避免露底）
LIMB_GAIN = 1.00       # 悬空肢体整块微摆倍率（腿与鞋一体，柔和不过摆）
LIGHT_GAIN = 0.52      # 全局光斑强度压低，主光改由场景内部分层自发光驱动
DRIFT_GAIN = 0.70      # 光斑漂移倍率
MOTE_GAIN = 1.05       # 浮尘密度倍率
BG_PARALLAX = 0.0      # 背景与人物严格同步，杜绝木板/墙面等静止结构相对滑动
BEAT_GAIN = 0.20       # 鼓点整帧脉冲压到极轻，避免一跳一跳的眩晕感
ZOOM_GAIN = 0.55       # 镜头慢推拉幅度倍率
PAN_GAIN = 0.25        # 镜头摇移幅度倍率
BREATH_GAIN = 0.016    # 随音乐双向缩放呼吸半幅（约 ±1.1%~1.8%，平滑不晃眼）
BREATH_BEATS = 8.0     # 每 8 拍完成一次「吸—呼」，与乐句同频
SELF_GLOW_GAIN = 0.85  # 场景内分层自发光总强度（壁纸级柔和，不露光块）
BEAT_GLOW_GAIN = 0.45  # 音乐节拍对自发光的呼吸调制深度

_FEAT = json.load(open(os.path.join(ROOT, 'handoff/features.json')))
BEAT_TIMES = _FEAT['beat_times']


def beat_envelope(abs_t):
    """以每个节拍为中心的平滑高斯脉冲，用作自发光亮度脉冲（不频闪、不晃眼）。"""
    i = bisect.bisect_left(BEAT_TIMES, abs_t - 0.45)
    s = 0.0
    while i < len(BEAT_TIMES) and BEAT_TIMES[i] < abs_t + 0.45:
        d = (abs_t - BEAT_TIMES[i]) / 0.135
        s += math.exp(-0.5 * d * d)
        i += 1
    return min(1.0, s)


def load_rgba(path):
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None:
        return None
    if im.shape[2] == 3:
        rgb = cv2.cvtColor(im, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        return rgb, np.ones((H, W), np.float32)
    rgba = cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA).astype(np.float32) / 255
    return rgba[:, :, :3], rgba[:, :, 3]


def load_layers(frame, anchors):
    d = os.path.join(LAYERS, frame)
    p = os.path.join(d, 'L0_background.png')
    if not os.path.isfile(p):
        return None
    bg = cv2.cvtColor(cv2.imread(p), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    subj = load_rgba(os.path.join(d, 'L1_subject.png'))
    subj_a_guard = (subj[1] > 0.05) if subj else np.zeros((H, W), bool)
    light = cv2.cvtColor(cv2.imread(os.path.join(d, 'L3_light.png')),
                         cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    core_p = os.path.join(d, 'L3_self_core.png')
    halo_p = os.path.join(d, 'L3_self_halo.png')
    src_p = os.path.join(LAYERS, 'light_sources.json')
    self_core = self_halo = self_sources = None
    if os.path.isfile(core_p) and os.path.isfile(halo_p) and os.path.isfile(src_p):
        self_core = cv2.cvtColor(cv2.imread(core_p, cv2.IMREAD_UNCHANGED),
                                 cv2.COLOR_BGRA2RGBA).astype(np.float32) / 255
        self_halo = cv2.cvtColor(cv2.imread(halo_p, cv2.IMREAD_UNCHANGED),
                                 cv2.COLOR_BGRA2RGBA).astype(np.float32) / 255
        all_src = json.load(open(src_p))
        self_sources = all_src.get(frame, [])
    sprites = []
    for el in anchors.get('elements', []):
        sp_path = os.path.join(d, f"L2_motion_{el['name']}.png")
        if not os.path.isfile(sp_path):
            continue
        sp_im = load_rgba(sp_path)
        if sp_im is None:
            continue
        rgb, a = sp_im
        # 运行时保险：可动元素与人物主体严格互斥，防止双份影像拉伸头脸
        a = a * (~subj_a_guard).astype(np.float32)
        ys, xs = np.where(a > 0.01)
        if len(xs) < 4:
            continue
        x0, y0 = max(0, int(xs.min()) - 2), max(0, int(ys.min()) - 2)
        x1, y1 = min(W, int(xs.max()) + 3), min(H, int(ys.max()) + 3)
        aa = a[y0:y1, x0:x1]
        rr = rgb[y0:y1, x0:x1]
        el2 = dict(el)
        if el.get('type') != 'cloud':
            g = LIMB_GAIN if el.get('type') == 'limb' else MOTION_GAIN
            for k in ('deg', 'sway_x', 'sway_y'):
                if k in el2:
                    el2[k] = round(el2[k] * g, 3)
        sprites.append(dict(el=el2, name=el['name'], alpha=aa, premult=rr * aa[:, :, None],
                            sx0=x0, sy0=y0, mx=float(xs.mean()), my=float(ys.mean())))
    return dict(bg=bg, subj=subj, light=light, sprites=sprites,
                self_core=self_core, self_halo=self_halo, self_sources=self_sources)


def render_scene(still, anchors, out, dur=5.0, W=W, H=H, fps=30, crf=18):
    t0 = time.time()
    frame = anchors['frame']
    L = load_layers(frame, anchors)
    if L is None:
        # 图层未构建时回退到 v3
        return B.render_scene(still, anchors, out, dur=dur, W=W, H=H, fps=fps, crf=crf)
    bg, subj, light_layer, sprites = L['bg'], L['subj'], L['light'], L['sprites']
    self_core, self_halo, self_sources = L['self_core'], L['self_halo'], L['self_sources']
    cam = B.build_camera(anchors, dur, W, H)
    cam['beat_amp'] = float(cam.get('beat_amp') or 0.0) * BEAT_GAIN
    cam['z0'] = 1.0 + (cam['z0'] - 1.0) * ZOOM_GAIN
    cam['z1'] = 1.0 + (cam['z1'] - 1.0) * ZOOM_GAIN
    cam['c0'] = [0.5 + (cam['c0'][0] - 0.5) * PAN_GAIN, 0.5 + (cam['c0'][1] - 0.5) * PAN_GAIN]
    cam['c1'] = [0.5 + (cam['c1'][0] - 0.5) * PAN_GAIN, 0.5 + (cam['c1'][1] - 0.5) * PAN_GAIN]
    # 随音乐乐句的平滑双向缩放：全局绝对时间相位保证跨镜连续，不产生切换跳变
    bpm = float(cam.get('bpm') or 86.54)
    breath_period = 60.0 / bpm * BREATH_BEATS
    zg = float(B.arrangement_at(cam.get('abs_t0', 0.0) + dur * 0.5)[1])
    energy = float(cam.get('energy', 0.5))
    breath_amp = BREATH_GAIN * (0.72 + 0.45 * min(1.0, energy / 0.75)) * (0.55 + 0.45 * zg)
    still_after = float(cam.get('still_after', 1e9))

    rng = np.random.default_rng(anchors.get('seed', 32))
    grain = rng.uniform(1 - 0.05 * anchors.get('grain', 1.0),
                        1 + 0.05 * anchors.get('grain', 1.0), (H, W, 1)).astype(np.float32)
    m_gain = float(anchors.get('motes_gain', 1.0)) * MOTE_GAIN
    motes = []
    for _ in range(int(round(anchors.get('motes', 0) * MOTE_GAIN))):
        u = rng.random()
        if u < 0.16:      # 近景柔焦大光尘
            r, vy, ax, al, glow = rng.uniform(2.3, 3.8), rng.uniform(5, 12), rng.uniform(12, 26), rng.uniform(0.10, 0.19), True
        elif u < 0.72:    # 中景主体光尘
            r, vy, ax, al, glow = rng.uniform(1.1, 2.1), rng.uniform(9, 21), rng.uniform(8, 19), rng.uniform(0.15, 0.30), rng.random() < 0.35
        else:             # 远景细尘
            r, vy, ax, al, glow = rng.uniform(0.6, 1.2), rng.uniform(12, 26), rng.uniform(5, 12), rng.uniform(0.07, 0.15), False
        motes.append((rng.uniform(0, W), rng.uniform(0, H), r * m_gain, vy * m_gain, ax * m_gain,
                      rng.uniform(0, 6.28), al * min(1.3, m_gain), glow))

    light_spots = [(s['box'], s.get('strength', 0.16) * LIGHT_GAIN, s.get('period', 4.0),
                    s.get('phase', 0.0), s.get('drift_x', 12.0) * DRIFT_GAIN,
                    s.get('drift_y', 7.0) * DRIFT_GAIN, s.get('drift_period', 6.5))
                   for s in anchors.get('light_spots', [])]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    beam_masks = []
    for b in anchors.get('light_beams', []):
        sx, sy = b['x'] * W, b['y'] * H
        ang = math.radians(b.get('ang', 90.0))
        spread = math.radians(b.get('spread', 26.0))
        length = b.get('length', 0.75) * H
        dx, dy = xx - sx, yy - sy
        dist = np.sqrt(dx * dx + dy * dy)
        dotp = (dx * math.cos(ang) + dy * math.sin(ang)) / np.maximum(dist, 1e-3)
        theta = np.arccos(np.clip(dotp, -1, 1))
        ang_fall = np.clip(1 - theta / spread, 0, 1) ** 1.5
        rad_fall = np.clip(1 - dist / length, 0, 1) ** 1.35
        bm = (ang_fall * rad_fall * np.clip(dist / 18.0, 0, 1)).astype(np.float32)
        beam_masks.append((bm, b.get('strength', 0.055) * LIGHT_GAIN,
                           b.get('period', 5.0), b.get('phase', 0.0), b.get('sway', 8.0) * 0.45))
    beam_field = np.max([bm for bm, *_ in beam_masks], axis=0) if beam_masks else np.zeros((H, W), np.float32)

    wins = anchors.get('window_lights', [])
    events = {}
    if wins:
        sel = list(rng.choice(len(wins), size=min(3, len(wins)), replace=False))
        times = sorted([0.7 + i * 1.55 + rng.uniform(0, 0.35) for i in range(len(sel))])
        modes = ['on', 'off', 'off'][:len(sel)]
        rng.shuffle(modes)
        events = {int(idx): dict(t=round(tm, 2), mode=md) for idx, tm, md in zip(sel, times, modes)}

    light_masks = []
    for lb, _, _, _, dx_amp, dy_amp, _ in light_spots:
        x0, y0, x1, y1 = [int(round(v * (W if k % 2 == 0 else H))) for k, v in enumerate(lb)]
        pad = int(max(dx_amp, dy_amp)) + 6
        kw, kh = (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad
        gy, gx = np.mgrid[0:kh, 0:kw].astype(np.float32)
        rx, ry = max(1, (x1 - x0) / 2), max(1, (y1 - y0) / 2)
        g = np.clip(1 - np.sqrt(((gx - kw / 2) / rx) ** 2 + ((gy - kh / 2) / ry) ** 2), 0, 1) ** 1.6
        light_masks.append((g, x0 - pad, y0 - pad))

    hp = anchors.get('horizon_glow')
    glow_gain = anchors.get('glow_gain', 1.0) * 0.55
    N = int(round(fps * dur))
    cmd = [FF, '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps),
           '-i', '-', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', str(crf), '-preset', 'medium', out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    subj_rgb, subj_a = (subj[0], subj[1][:, :, None]) if subj else (None, None)

    for n in range(N):
        t = n / fps
        # L0 背景层：极缓视差（相对人物主体）；片头 0-8.4s 无音乐段完全静止
        if cam.get('abs_t0', 0.0) + t < cam.get('still_until', 0.0):
            pdx = pdy = 0.0
        else:
            bamp = BG_PARALLAX * (1.0 + 0.45 * float(anchors.get('wind', 0.0)))
            pdx = bamp * math.sin(2 * math.pi * t / 6.8 + 0.4)
            pdy = bamp * 0.62 * math.cos(2 * math.pi * t / 5.9 + 0.9)
        scene = cv2.warpAffine(bg, np.float32([[1, 0, pdx], [0, 1, pdy]]), (W, H),
                               flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        # L1 人物主体层：原位覆盖、严格静止
        if subj_rgb is not None:
            scene = scene * (1 - subj_a) + subj_rgb * subj_a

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

        z, cx, cy, env = B.camera_at(t, dur, cam, W, H)
        # 平滑音乐呼吸（放大—缩小）：片头 8.4s 与片尾署名卡完全静止，两端渐入渐出
        abs_t = cam.get('abs_t0', 0.0) + t
        fin = min(1.0, max(0.0, (abs_t - B.MUSIC_START) / 1.8))
        fout = min(1.0, max(0.0, (still_after - abs_t) / 2.0))
        fade = (fin * fin * (3 - 2 * fin)) * (fout * fout * (3 - 2 * fout))
        # 慢推拉与构图偏移同样随 fade 渐入，杜绝 F02 跨过 8.4s 音乐起点时的单帧跳变
        z = 1.0 + (z - 1.0) * fade
        cx = W / 2 + (cx - W / 2) * fade
        cy = H / 2 + (cy - H / 2) * fade
        z *= 1.0 + breath_amp * math.sin(2 * math.pi * (abs_t - B.MUSIC_START) / breath_period) * fade

        # L3a 原图光源高光层：独立缓慢漂移 + 呼吸（只提亮）
        ldx = 4 * math.sin(2 * math.pi * t / 6.8 + 0.3)
        ldy = 2.5 * math.cos(2 * math.pi * t / 5.5 + 1.1)
        lw = 0.10 * (0.5 + 0.5 * math.sin(2 * math.pi * t / 4.4 + 0.6))
        ll = cv2.warpAffine(light_layer, np.float32([[1, 0, ldx], [0, 1, ldy]]), (W, H),
                            flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        scene[:] = 1 - (1 - scene) * (1 - ll * lw)

        # L3b 光斑：双频漂移 + 明暗呼吸（只提亮）
        for (lm, lx, ly), (_, strength, period, phase, dx_amp, dy_amp, dper) in zip(light_masks, light_spots):
            w = strength * (0.5 + 0.5 * math.sin(2 * math.pi * t / period + phase)) * (0.94 + 0.06 * env)
            dx = dx_amp * (0.72 * math.sin(2 * math.pi * t / dper + phase)
                           + 0.28 * math.sin(2 * math.pi * t / (dper * 1.7) + phase + 1.1))
            dy = dy_amp * (0.72 * math.cos(2 * math.pi * t / (dper * 0.73) + phase * 1.3)
                           + 0.28 * math.cos(2 * math.pi * t / (dper * 2.1) + phase))
            px, py = int(round(lx + dx)), int(round(ly + dy))
            ph, pw = lm.shape
            X0, Y0, X1, Y1 = max(0, px), max(0, py), min(W, px + pw), min(H, py + ph)
            if X1 <= X0 or Y1 <= Y0:
                continue
            g = lm[Y0 - py:Y1 - py, X0 - px:X1 - px, None] * w
            reg = scene[Y0:Y1, X0:X1]
            reg[:] = 1 - (1 - reg) * (1 - np.array([1.0, 0.78, 0.48], np.float32) * g)

        # 稀疏窗灯
        for idx, ev in events.items():
            wl = wins[idx]
            st = min(1.0, max(0.0, (t - ev['t']) / 0.55))
            if st > 0.001:
                wx, wy = int(wl['x'] * W), int(wl['y'] * H)
                wx1, wy1 = min(W, wx + max(1, int(wl['w'] * W))), min(H, wy + max(1, int(wl['h'] * H)))
                if ev['mode'] == 'on':
                    patch = np.full((wy1 - wy, wx1 - wx, 3), 1, np.float32) * np.array([1.0, 0.82, 0.46], np.float32)
                    screen_patch(scene, patch, wx, wy, 0.42 * st, W, H)
                else:
                    scene[wy:wy1, wx:wx1] *= (1 - 0.34 * st)

        # 烟囱白烟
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

        # L3s 场景内部分层自发光：只从真实光源（灯芯/窗格/夕阳/霓虹）内部发亮，
        # 光晕受人物遮挡且随音乐节拍呼吸，不再是整幅贴上去的光斑。
        if self_sources:
            be = beat_envelope(abs_t)
            zg_l = float(B.arrangement_at(abs_t)[1])
            for s in self_sources:
                x0, y0, x1, y1 = s['box']
                pulse = 0.64 + 0.36 * math.sin(2 * math.pi * abs_t / s['period'] + s['phase'])
                w = (SELF_GLOW_GAIN * s['gain'] * pulse
                     * (0.70 + BEAT_GLOW_GAIN * be)
                     * (0.68 + 0.32 * zg_l) * fade)
                if w < 0.002:
                    continue
                reg = scene[y0:y1, x0:x1]
                c = self_core[y0:y1, x0:x1][:, :, :3] * (w * 1.15)
                reg[:] = 1 - (1 - reg) * (1 - c)
                h = self_halo[y0:y1, x0:x1][:, :, :3] * (w * 0.55)
                reg[:] = 1 - (1 - reg) * (1 - h)

        # L2 可动元素层：绕锚点刚体微摆
        for sp in sprites:
            A, pivot, tx, ty = B.sprite_motion(sp['el'], t, dur, W, H, sp)
            B.compose_sprite(scene, sp, A, pivot, tx, ty)
        if anchors.get('occ_fix'):
            pass

        # L3c 体积光束
        for bm, strength, period, phase, sway in beam_masks:
            w = strength * (0.58 + 0.42 * math.sin(2 * math.pi * t / period + phase)) * (0.94 + 0.06 * env)
            sh = int(round(sway * math.sin(2 * math.pi * t / 7.0 + phase)))
            Y0, Y1 = max(0, sh), min(H, H + sh)
            if Y1 <= Y0:
                continue
            g = bm[Y0 - sh:Y1 - sh, :, None] * w
            reg = scene[Y0:Y1]
            reg[:] = 1 - (1 - reg) * (1 - np.array([1.0, 0.80, 0.52], np.float32) * g)

        # 统一镜头相似变换
        mx = (cx + (xx - W / 2) / z).astype(np.float32)
        my = (cy + (yy - H / 2) / z).astype(np.float32)
        arr = cv2.remap(scene, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

        # L4 三层浮尘（屏幕坐标，户外叠加横向阵风漂移）
        wind = float(anchors.get('wind', 0.0))
        wind_drift = wind * (3.5 * t + 1.2 * math.sin(2 * math.pi * t / 6.2 + 0.6))
        for mx0, my0, r, vy0, a0, ph, al, glow in motes:
            yy2 = ((my0 - t * vy0) % H + H) % H
            xx2 = (mx0 + math.sin(t * 0.55 + ph) * a0 + wind_drift * (0.7 + 0.55 * (r / 3.5))) % W
            tw = 0.78 + 0.22 * math.sin(2 * math.pi * t / (2.8 + (ph % 1.4)) + ph)
            bf = float(beam_field[min(H - 1, int(yy2)), min(W - 1, int(xx2))])
            aa = min(0.48, al * tw * (1 + 1.2 * bf))
            if glow:
                g = rz(GLOW_WARM, max(7, int(r * 7)))
                screen_patch(arr, g, xx2 - g.shape[1] / 2, yy2 - g.shape[0] / 2, aa * 0.45, W, H)
            dot(arr, xx2, yy2, r, (255, 236, 198), aa, W, H)

        # L5 纸纹（屏幕坐标锁定）
        low, high = arr * 2 * grain, 1 - 2 * (1 - arr) * (1 - grain)
        arr = arr * 0.95 + np.where(arr < 0.5, low, high) * 0.05
        proc.stdin.write((np.clip(arr, 0, 1) * 255).astype(np.uint8).tobytes())

    proc.stdin.close()
    proc.wait()
    print('v4 layered', out, round(os.path.getsize(out) / 1024 / 1024, 2), 'MB',
          f'{time.time()-t0:.1f}s', '| layers: sprites', len(sprites), 'subject', subj is not None, flush=True)
    return out


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--still', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--anchors', default='breath_anchors.json')
    ap.add_argument('--dur', type=float, default=5.0)
    ap.add_argument('--crf', type=int, default=18)
    a = ap.parse_args()
    A = json.load(open(a.anchors))
    key = os.path.splitext(os.path.basename(a.still))[0]
    render_scene(a.still, A[key], a.out, dur=a.dur, crf=a.crf)
