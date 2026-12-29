#!/usr/bin/env python3
"""场景自检：把「看视频找 bug」变成「跑脚本报错」。

用法：
  python3 check_scene.py                 # 检查 breath_anchors.json 里所有 scene2 帧
  python3 check_scene.py --frames F01 F02 F09
退出码 0 = 全部通过（可能有警告），1 = 有硬失败。

检查项：
  1. 元素抠像健康度：每个 element 是否都抠出 sprite；掩码面积占框比是否异常（过小=没扣到，几乎满框=溢出）
  2. 擦除波及面：clean 底图与源图差异像素是否远大于元素面积（inpaint 波及过广会留脏边）
  3. 元素位移：全程是否飘出画面；单元素 4~5 秒位移是否过大
  4. 车辆车道：有 road_fit 的帧，车在 0~dur 全程是否都落在「虚线 ~ 路缘线」之间
  5. 镜头：z 是否有限、缩放范围是否过大
"""
import argparse, json, math, os, sys
import cv2
import numpy as np

import breath_scene2 as b2

ROOT = os.path.dirname(os.path.abspath(__file__))


def find_still(stills_dir, frame):
    for ext in ('.png', '.jpg', '.jpeg'):
        p = os.path.join(stills_dir, frame + ext)
        if os.path.exists(p):
            return p
    return None


def check_frame(still, anchors, name, W=720, H=1280, dur=5.0):
    fails, warns = [], []
    key = os.path.splitext(os.path.basename(still))[0] + '_' + str(W) + 'x' + str(H)
    src = cv2.cvtColor(cv2.resize(cv2.imread(still), (W, H), interpolation=cv2.INTER_AREA),
                       cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    clean, sprites, occ = b2.prepare_scene(anchors, src, key, still, W, H)

    # 1) 抠像健康度
    els = anchors.get('elements', [])
    have = {sp['name'] for sp in sprites}
    for el in els:
        if el['name'] not in have:
            fails.append(f"元素 {el['name']}({el['type']}) 没有生成 sprite")
    for sp in sprites:
        el = sp['el']
        a = sp['alpha']
        px = int((a > 0.5).sum())
        box = el.get('box_px')
        if box is None and 'box' in el:
            box = [el['box'][0] * W, el['box'][1] * H, el['box'][2] * W, el['box'][3] * H]
        barea = max(1.0, (box[2] - box[0]) * (box[3] - box[1])) if box else float(a.size)
        ratio = px / barea
        if px < 4:
            fails.append(f"{sp['name']} 掩码像素过少({px}px)")
        elif ratio < 0.015:
            warns.append(f"{sp['name']}({el['type']}) 掩码只占框 {ratio*100:.1f}%（{px}px），可能没抠到")
        elif el['type'] != 'cloud' and ratio > 0.985:
            warns.append(f"{sp['name']}({el['type']}) 掩码几乎铺满框（{ratio*100:.1f}%），可能溢出到背景")
        elif el['type'] == 'cloud' and ratio > 2.2:
            warns.append(f"{sp['name']}(cloud) 掩码面积是框的 {ratio:.1f} 倍，云分割吃到框外了")

    # 2) 擦除波及面
    diff = np.abs(clean - src).mean(2) > 0.02
    n_diff = int(diff.sum())
    area = int(sum(int((sp['alpha'] > 0.05).sum()) for sp in sprites))
    if n_diff > max(3.0 * area, 0.25 * W * H):
        warns.append(f"clean 与源图差异 {n_diff}px，远大于元素面积 {area}px（inpaint 可能波及过广）")

    # 3) 元素位移 / 出画
    max_disp = {}
    for sp in sprites:
        el = sp['el']
        worst = 0.0
        for k in range(21):
            t = dur * k / 20.0
            _, _, tx, ty = b2.sprite_motion(el, t, dur, W, H, sp)
            cx, cy = sp['mx'] + tx, sp['my'] + ty
            worst = max(worst, math.hypot(tx, ty))
            if cx < -10 or cx > W + 10 or cy < -10 or cy > H + 10:
                fails.append(f"{sp['name']} 在 t={t:.1f}s 飘出画面：({cx:.0f},{cy:.0f})")
                break
        max_disp[sp['name']] = round(worst, 1)
        if worst > 0.25 * min(W, H):
            warns.append(f"{sp['name']} 位移 {worst:.0f}px 偏大，确认是否合理")

    # 4) 车辆车道
    fit = anchors.get('road_fit')
    cars = [sp for sp in sprites if sp['el']['type'] == 'car']
    if cars and fit and fit.get('curb'):
        a, b, y0 = fit['curb']
        cw = float(fit.get('curb_w', 1.4))
        dash = fit.get('dash')
        for sp in cars:
            el = sp['el']
            bad = []
            for k in range(21):
                t = dur * k / 20.0
                _, _, tx, ty = b2.sprite_motion(el, t, dur, W, H, sp)
                cx, cy = sp['mx'] + tx, sp['my'] + ty
                xc = a + b * (cy - y0)
                left = (dash[0] + dash[1] * (cy - y0)) if dash else xc - 45.0
                if not (left + 1.0 <= cx <= xc - cw - 1.0):
                    bad.append((round(t, 1), round(cx, 1), round(left, 1), round(xc, 1)))
            if bad:
                fails.append(f"{el['name']} 压线/出车道: " + "; ".join(str(x) for x in bad[:4]))
    elif cars and not fit:
        warns.append("有车辆元素但未配置 road_fit，无法校验车道")

    # 5) 镜头
    cam = b2.build_camera(anchors, dur, W, H)
    zs = [b2.camera_at(dur * k / 20, dur, cam, W, H)[0] for k in range(21)]
    if not all(math.isfinite(z) for z in zs):
        fails.append("camera z 出现 NaN/Inf")
    if min(zs) < 0.95 or max(zs) > 1.4:
        warns.append(f"镜头缩放 {min(zs):.3f}~{max(zs):.3f} 偏大，可能裁掉过多画面")

    return fails, warns, dict(sprites=len(sprites), cam=(round(min(zs), 3), round(max(zs), 3)),
                              max_disp=max_disp, n_diff=n_diff, area=area)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stills', default=os.path.join(ROOT, 'handoff/assets/stills'))
    ap.add_argument('--anchors', default=os.path.join(ROOT, 'breath_anchors.json'))
    ap.add_argument('--frames', nargs='+', default=None)
    ap.add_argument('--dur', type=float, default=5.0)
    ap.add_argument('--shots', default=None)
    ap.add_argument('--features', default=None)
    args = ap.parse_args()
    if args.shots:
        b2.SHOTS_PATH = args.shots
    if args.features:
        b2.FEATURES_PATH = args.features
    A = json.load(open(args.anchors))
    frames = args.frames or [k for k in A if isinstance(A[k], dict) and A[k].get('scene2')]
    total_fail = 0
    for fr in frames:
        still = find_still(args.stills, fr)
        if not still or fr not in A:
            print(f'[{fr}] 跳过：找不到静帧或锚点')
            continue
        fails, warns, info = check_frame(still, A[fr], fr, dur=args.dur)
        status = 'FAIL' if fails else ('WARN' if warns else 'PASS')
        print(f'[{fr}] {status}  sprites={info["sprites"]}  cam={info["cam"]}  '
              f'cleanΔ={info["n_diff"]}px  elem={info["area"]}px  disp={info["max_disp"]}')
        for w in warns:
            print('   ⚠', w)
        for f in fails:
            print('   ✗', f)
        total_fail += len(fails)
    sys.exit(1 if total_fail else 0)


if __name__ == '__main__':
    main()
