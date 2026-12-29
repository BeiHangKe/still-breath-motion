"""
《水泥季节》静帧分层构建器 v4
============================
把 40 张合成静帧真正拆成独立 RGBA 图层（可单独查看、调参、返工）：
  layers/Fxx/L0_background.png      干净背景（inpaint 掉人物与可动元素）
  layers/Fxx/L1_subject.png         人物主体（严格静止，不参与局部摆动）
  layers/Fxx/L2_motion_<name>.png   可动元素 sprite（发丝/布幔/落叶/飘纸等）
  layers/Fxx/L3_light.png           原图光源高光提取层（独立漂移/呼吸）
  layers/layer_manifest.json        分层清单与运动参数

全部基于 SAM2 抠像 + 原图像素，不新增任何物体。
用法：python3 build_layers.py [--frames F09 F26]
"""
import argparse, cv2, glob, json, os, sys, time
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import breath_scene2 as B

LAYERS = os.path.join(ROOT, 'layers')
ANCHORS = json.load(open(os.path.join(ROOT, 'breath_anchors.json')))
W, H = 720, 1280

# 人物主体框（720x1280），None 表示该帧无人物主体
SUBJECT_BOX = {
 'F01': None, 'F02': [380, 460, 510, 780], 'F03': None,
 'F04': [180, 400, 370, 1280], 'F05': [360, 430, 610, 1020],
 'F06': [180, 420, 540, 1120], 'F07': [530, 380, 720, 1140],
 'F08': None, 'F09': [95, 235, 425, 1180],
 'F10': [575, 590, 690, 910], 'F11': [140, 0, 500, 720],
 'F12': [320, 470, 490, 1100], 'F13': [270, 230, 640, 1280],
 'F14': None, 'F15': [400, 460, 570, 1040],
 'F16': [130, 480, 300, 1170], 'F17': None,
 'F18': None, 'F19': [320, 580, 570, 1180],
 'F20': [430, 480, 580, 980], 'F21': [500, 280, 720, 1280],
 'F22': [160, 220, 480, 1120], 'F23': [10, 170, 330, 1280],
 'F24': [300, 280, 640, 1120], 'F25': [330, 440, 500, 1020],
 'F26': [180, 410, 470, 1070], 'F27': [280, 360, 540, 1100],
 'F28': [200, 290, 510, 1280], 'F29': None, 'F30': None,
 'F31': None, 'F32': [260, 480, 490, 1100],
 'F33': [35, 430, 285, 1280], 'F34': [360, 230, 580, 1100],
 'F35': [175, 700, 440, 1280], 'F36': None, 'F37': None,
 'F38': [280, 460, 590, 1180], 'F39': None,
 'F40': [400, 740, 530, 1230],
}


def imread_rgb(path):
    im = cv2.imread(path)
    im = cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0


def subject_mask(frame, still):
    box = SUBJECT_BOX.get(frame)
    if box is None:
        return None
    p = os.path.join(B.MASK_CACHE, f'{frame}__SUBJECT.npy')
    if not os.path.exists(p):
        os.makedirs(B.MASK_CACHE, exist_ok=True)
        import torch
        proc, model = B.sam()
        img = Image.open(still).convert('RGB').resize((W, H), Image.LANCZOS)
        inp = proc(images=img, input_boxes=[[box]], return_tensors='pt')
        with torch.no_grad():
            out = model(**inp)
        pm = proc.post_process_masks(out.pred_masks, inp['original_sizes'])[0][0]
        j = int(out.iou_scores[0, 0].argmax())
        m = B._clean_mask(pm[j].numpy() > 0, 'largest')
        np.save(p, m)
    return np.load(p)


def light_layer(src, frame):
    """提取原图高光/光源区域（RGB，黑底加光），用于独立漂移呼吸"""
    lum = cv2.cvtColor((src * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    warm = src[:, :, 0] * 0.55 + src[:, :, 1] * 0.32 + src[:, :, 2] * 0.13
    hi = np.clip((warm * 255 - 120) / 135, 0, 1)
    hi = cv2.GaussianBlur(hi, (0, 0), 9)
    # 抑制大面积平坦亮面，只保留局部高光与光源
    bg = cv2.GaussianBlur(hi, (0, 0), 60)
    hi = np.clip(hi - 0.45 * bg, 0, 1)
    out = src * hi[:, :, None]
    return np.clip(out * 1.6, 0, 1)


def save_rgba(path, rgb, alpha):
    a = np.clip(alpha, 0, 1) * 255
    rgba = np.dstack([np.clip(rgb, 0, 1) * 255, a]).astype(np.uint8)
    cv2.imwrite(path, cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))


def _largest_cc(m):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), 8)
    if n <= 1:
        return m
    return (lab == (1 + np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)


def build_one(frame):
    """三层严格互斥：L0 背景 / L1 人物 / L2 可动元素，杜绝重影与静止结构位移。"""
    still = B.still_path(frame) if hasattr(B, 'still_path') else glob.glob(
        os.path.join(ROOT, 'handoff/assets/stills', frame + '.*'))[0]
    src = imread_rgb(still)
    A = ANCHORS[frame]
    clean, sprites, occ = B.prepare_scene(A, src, frame, still, W, H)
    sm = subject_mask(frame, still)
    sm_bool = (sm > 0) if sm is not None else np.zeros((H, W), bool)
    # 填平人物蒙版内部小洞，保证头脸轮廓完整不被误判为可动区
    sm_solid = cv2.morphologyEx(sm_bool.astype(np.uint8), cv2.MORPH_CLOSE,
                                np.ones((9, 9), np.uint8))
    sm_solid = _largest_cc(sm_solid).astype(bool)

    # 肢体元素（如高楼悬空腿）：整块从人物主体让渡给 L2，腿与鞋作为一体微摆，
    # 避免只抠到鞋导致「光鞋子动、腿不动」的断裂感；L1/L2 仍严格互斥。
    limb_mask = np.zeros((H, W), np.float32)
    for sp in sprites:
        if sp['el'].get('type') != 'limb':
            continue
        a = sp['alpha']
        x0, y0 = sp['sx0'], sp['sy0']
        ah, aw = a.shape
        limb_mask[y0:y0 + ah, x0:x0 + aw] = np.maximum(
            limb_mask[y0:y0 + ah, x0:x0 + aw], a)
    if limb_mask.max() > 0.5:
        sm_solid = (sm_solid & (limb_mask <= 0.5)).astype(np.uint8)
        sm_solid = _largest_cc(sm_solid).astype(bool)

    # QA-1：剔除误含人物主体（脸/头/身体）的可动元素，避免摆动时牵动五官
    valid, dropped = [], []
    drop_mask = np.zeros((H, W), np.float32)
    for sp in sprites:
        a = sp['alpha']
        x0, y0, ah, aw = sp['sx0'], sp['sy0'], a.shape[0], a.shape[1]
        sm_loc = sm_solid[y0:y0 + ah, x0:x0 + aw]
        ab = a > 0.10
        tot = int(ab.sum())
        ratio = float((ab & sm_loc).sum()) / max(1, tot)
        name = sp['el']['name']
        is_limb = sp['el'].get('type') == 'limb'
        if tot < 30 or (not is_limb
                        and sp['el'].get('type') in ('hair', 'fabric', 'foliage', 'cloud', 'bird')
                        and ratio > 0.45):
            dropped.append(f'{name}({ratio:.2f})')
            drop_mask[y0:y0 + ah, x0:x0 + aw] = np.maximum(
                drop_mask[y0:y0 + ah, x0:x0 + aw], a)
            continue
        # QA-2：保留元素严格扣除人物主体，L1 与 L2 零重叠
        if not is_limb:
            sp['alpha'] = a * (~sm_loc).astype(np.float32)
        if float((sp['alpha'] > 0.05).sum()) < 20:
            dropped.append(f'{name}(empty)')
            continue
        valid.append(sp)
    # 被剔除元素区域恢复原始像素（clean 之前把它们当成可动区修补过）
    dm = np.clip(drop_mask, 0, 1)[:, :, None]
    clean = clean * (1 - dm) + src * dm

    # 汇总所有可动元素占用区
    occ_el = np.zeros((H, W), np.uint8)
    for sp in valid:
        x0, y0, ah, aw = sp['sx0'], sp['sy0'], sp['alpha'].shape[0], sp['alpha'].shape[1]
        occ_el[y0:y0 + ah, x0:x0 + aw] |= (sp['alpha'] > 0.05).astype(np.uint8)
    occ_el = cv2.dilate(occ_el, np.ones((3, 3), np.uint8))

    out_dir = os.path.join(LAYERS, frame)
    os.makedirs(out_dir, exist_ok=True)
    # L1 人物层：扣除可动元素区
    if sm is not None:
        sm_soft = cv2.GaussianBlur(sm_solid.astype(np.float32), (0, 0), 0.8)
        sm_soft = sm_soft * (occ_el == 0).astype(np.float32)
        save_rgba(os.path.join(out_dir, 'L1_subject.png'), src, sm_soft)
        fg = (sm_solid | (occ_el > 0)).astype(np.uint8)
    else:
        save_rgba(os.path.join(out_dir, 'L1_subject.png'),
                  np.zeros_like(src), np.zeros((H, W), np.float32))
        fg = (occ_el > 0).astype(np.uint8)
    # L0 背景层：整体修补人物 + 全部可动元素，视差恒为 0
    fg_d = cv2.dilate(fg, np.ones((5, 5), np.uint8))
    bg = cv2.inpaint(cv2.cvtColor((clean * 255).astype(np.uint8), cv2.COLOR_RGB2BGR),
                     fg_d * 255, 3, cv2.INPAINT_TELEA)
    bg = cv2.cvtColor(bg, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    cv2.imwrite(os.path.join(out_dir, 'L0_background.png'),
                cv2.cvtColor((bg * 255).astype(np.uint8), cv2.COLOR_RGB2BGR))
    # L2 可动元素独立 RGBA 图层（先清掉旧残留，避免被 QA 拦截的元素仍留在目录）
    for old in glob.glob(os.path.join(out_dir, 'L2_motion_*.png')):
        os.remove(old)
    names = []
    for sp in valid:
        name = sp['el']['name']
        x0, y0 = sp['sx0'], sp['sy0']
        a = sp['alpha']
        ah, aw = a.shape
        rgb = np.zeros((H, W, 3), np.float32)
        alpha = np.zeros((H, W), np.float32)
        rgb[y0:y0 + ah, x0:x0 + aw] = src[y0:y0 + ah, x0:x0 + aw]
        alpha[y0:y0 + ah, x0:x0 + aw] = a
        save_rgba(os.path.join(out_dir, f'L2_motion_{name}.png'), rgb, alpha)
        names.append(name)
    # L3 光源层
    lt = light_layer(src, frame)
    cv2.imwrite(os.path.join(out_dir, 'L3_light.png'),
                cv2.cvtColor((lt * 255).astype(np.uint8), cv2.COLOR_RGB2BGR))
    # QA-3：互斥性与静态区重建误差
    l1 = cv2.imread(os.path.join(out_dir, 'L1_subject.png'), cv2.IMREAD_UNCHANGED)[:, :, 3]
    overlap = int(((l1 > 13) & (occ_el > 0)).sum())
    static = (fg_d == 0)
    recon_err = float(np.mean(np.abs(bg[static] - src[static]))) if static.any() else 0.0
    qa = dict(overlap=overlap, recon_err=round(recon_err, 5), dropped=dropped)
    if dropped or overlap or recon_err > 0.02:
        print(f'   [QA] {frame} overlap={overlap} recon_err={recon_err:.4f} dropped={dropped}',
              flush=True)
    return dict(frame=frame, subject=bool(sm is not None), motion=names, qa=qa,
                background='L0_background.png', light='L3_light.png')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', nargs='*', default=None)
    a = ap.parse_args()
    frames = a.frames or [f'F{i:02d}' for i in range(1, 41)]
    t0 = time.time()
    man_path = os.path.join(LAYERS, 'layer_manifest.json')
    man = json.load(open(man_path)) if os.path.exists(man_path) else {}
    for i, f in enumerate(frames):
        t = time.time()
        man[f] = build_one(f)
        print(f'[{i+1:02d}/{len(frames)}] {f} layers: subject={man[f]["subject"]} '
              f'motion={len(man[f]["motion"])} ({time.time()-t:.1f}s)', flush=True)
    json.dump(man, open(man_path, 'w'), ensure_ascii=False, indent=1)
    print('ALL LAYERS DONE', round(time.time() - t0, 1), 's', flush=True)
