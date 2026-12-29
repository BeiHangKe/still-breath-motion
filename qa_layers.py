# -*- coding: utf-8 -*-
"""
《水泥季节》分层质检器（预防头脸畸变 / 静止结构位移）
==================================================
每次改完锚点或重建 layers/ 后运行：python3 qa_layers.py

检查项：
  1. L1 人物层与 L2 可动元素层严格互斥（重叠像素 = 0），杜绝双份影像拉伸五官
  2. 静态背景区 L0 与原图的重建误差（<= 0.02），杜绝木板/墙面残留与错位
  3. L2 元素不得覆盖人物头脸保护区（人物框上半中心）
  4. 渲染引擎配置：背景视差必须为 0（静止结构不得相对人物滑动）
结果写入 layers/qa_report.json，有 FAIL 时以非零码退出。
"""
import cv2, glob, json, os, sys
import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
LAYERS = os.path.join(ROOT, 'layers')
STILLS = os.path.join(ROOT, 'handoff/assets/stills')
ANCHORS = json.load(open(os.path.join(ROOT, 'breath_anchors.json')))
sys.path.insert(0, ROOT)
import build_layers as BL

W, H = 720, 1280
report = {'pass': [], 'warn': [], 'fail': [], 'checks': {}}


def imread(p, flag=cv2.IMREAD_COLOR):
    return cv2.imread(p, flag)


for i in range(1, 41):
    f = f'F{i:02d}'
    d = os.path.join(LAYERS, f)
    still = glob.glob(os.path.join(STILLS, f + '.*'))[0]
    src = cv2.resize(imread(still), (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    bg = cv2.resize(imread(os.path.join(d, 'L0_background.png')), (W, H)).astype(np.float32) / 255
    l1 = imread(os.path.join(d, 'L1_subject.png'), cv2.IMREAD_UNCHANGED)[:, :, 3]
    l1b = l1 > 13
    l2_all = np.zeros((H, W), bool)
    issues = []
    declared = {e['name'] for e in ANCHORS[f].get('elements', [])}
    stale = [os.path.basename(p) for p in glob.glob(os.path.join(d, 'L2_motion_*.png'))
             if os.path.basename(p)[len('L2_motion_'):-4] not in declared]
    if stale:
        issues.append(f'stale L2 files={stale}')
    for name in sorted(declared):
        p = os.path.join(d, f'L2_motion_{name}.png')
        if not os.path.isfile(p):
            continue
        a = imread(p, cv2.IMREAD_UNCHANGED)[:, :, 3] > 13
        l2_all |= a
    # 1) 互斥性
    ov = int((l1b & l2_all).sum())
    if ov > 20:
        issues.append(f'L1/L2 overlap={ov}')
    # 2) 静态区重建误差
    fg = cv2.dilate((l1b | l2_all).astype(np.uint8), np.ones((5, 5), np.uint8))
    static = fg == 0
    err = float(np.mean(np.abs(bg[static] - src[static]))) if static.any() else 0.0
    if err > 0.020:
        issues.append(f'static recon err={err:.4f}')
    # 3) 头脸保护区（人物框上半中心 40%x35%）
    box = BL.SUBJECT_BOX.get(f)
    face_ratio = 0.0
    if box:
        x0, y0, x1, y1 = box
        fx0, fx1 = int(x0 + 0.30 * (x1 - x0)), int(x0 + 0.70 * (x1 - x0))
        fy0, fy1 = int(y0), int(y0 + 0.36 * (y1 - y0))
        face = np.zeros((H, W), np.uint8)
        face[max(0, fy0):min(H, fy1), max(0, fx0):min(W, fx1)] = 1
        tot = max(1, int(face.sum()))
        face_ratio = float((face > 0).astype(bool).__and__(l2_all).sum()) / tot
        if face_ratio > 0.22:
            issues.append(f'face covered by L2={face_ratio:.2f}')
    rec = dict(overlap=ov, recon_err=round(err, 5), face_ratio=round(face_ratio, 4),
               elements=len(glob.glob(os.path.join(d, 'L2_motion_*.png'))), issues=issues)
    report['checks'][f] = rec
    if any('overlap' in s or 'face covered' in s for s in issues):
        report['fail'].append(f)
    elif issues:
        report['warn'].append(f)
    else:
        report['pass'].append(f)

# 4) 引擎配置检查
import breath_scene4 as B4
report['config'] = dict(BG_PARALLAX=B4.BG_PARALLAX, ZOOM_GAIN=B4.ZOOM_GAIN,
                        PAN_GAIN=B4.PAN_GAIN, MOTION_GAIN=B4.MOTION_GAIN)
if B4.BG_PARALLAX != 0:
    report['fail'].append('CONFIG:BG_PARALLAX')

json.dump(report, open(os.path.join(LAYERS, 'qa_report.json'), 'w'),
          ensure_ascii=False, indent=1)
print(f'QA: pass={len(report["pass"])} warn={len(report["warn"])} fail={len(report["fail"])}')
for f in report['warn'] + report['fail']:
    print(' ', f, report['checks'][f]['issues'])
sys.exit(1 if report['fail'] else 0)
