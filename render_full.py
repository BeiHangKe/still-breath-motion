"""
《水泥季节》全曲合片管线 v4（分层驱动）
===========================
1) 按 shots.json 逐镜头渲染 720x1280 分层呼吸感片段（breath_scene4.py + layers/）
2) 0.32s 叠化转场 + 升采样 1080x1920
3) 叠加三行滚动双语字幕、片头标题卡、片尾署名卡（handoff/renderer/lyrics.py）
4) 合入 master.wav，输出全曲 MP4 与副歌短版
用法：python3 render_full.py [--clips-dir DIR] [--out OUT]
"""
import argparse, glob, json, math, os, subprocess, sys, time
import cv2, numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'handoff', 'renderer'))
import breath_scene4
import lyrics
from lib import W, H, FPS
from breath_pipeline import FF

SHOTS = json.load(open(os.path.join(ROOT, 'handoff/audio/shots.json')))
ANCHORS = json.load(open(os.path.join(ROOT, 'breath_anchors.json')))
MASTER = os.path.join(ROOT, 'handoff/master.wav')
DUR = float(SHOTS[-1]['t1'])
TOTAL = int(round(DUR * FPS))


def still_path(frame):
    hits = glob.glob(os.path.join(ROOT, 'handoff/assets/stills', frame + '.*'))
    if not hits:
        raise FileNotFoundError(frame)
    return hits[0]


def render_clips(clips_dir, force=False):
    os.makedirs(clips_dir, exist_ok=True)
    for i, s in enumerate(SHOTS):
        frame = s['p']
        out = os.path.join(clips_dir, f'{frame}.mp4')
        if not force and os.path.isfile(out) and os.path.getsize(out) > 50000:
            print(f'[{i+1:02d}/40] reuse {frame}', flush=True)
            continue
        dur = round(float(s['t1']) - float(s['t0']), 3)
        t = time.time()
        breath_scene4.render_scene(still_path(frame), ANCHORS[frame], out,
                                   dur=dur, W=720, H=1280, fps=FPS, crf=14)
        print(f'[{i+1:02d}/40] clip {frame} {dur:.2f}s ({time.time()-t:.1f}s)', flush=True)


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class ClipReader:
    """顺序读取镜头片段；可回读任意帧（用于叠化）"""
    def __init__(self, path):
        self.cap = cv2.VideoCapture(path)
        self.n = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.idx = -1

    def frame(self, k):
        k = min(max(0, k), max(0, self.n - 1))
        if k != self.idx:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, k)
            self.idx = k
        ok, f = self.cap.read()
        if not ok:
            return None
        return cv2.cvtColor(f, cv2.COLOR_BGR2RGB)

    def release(self):
        self.cap.release()


def compose(clips_dir, out_mp4):
    readers = [ClipReader(os.path.join(clips_dir, s['p'] + '.mp4')) for s in SHOTS]
    td_frames = max(1, int(round(0.32 * FPS)))
    cmd = [FF, '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS),
           '-i', '-', '-i', MASTER, '-map', '0:v:0', '-map', '1:a:0',
           '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p',
           '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-shortest', '-movflags', '+faststart', out_mp4]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    t0 = time.time()
    cur_shot = -1
    for fi in range(TOTAL):
        t = fi / FPS
        k = next((i for i, s in enumerate(SHOTS) if s['t0'] <= t < s['t1']), len(SHOTS) - 1)
        if k != cur_shot:
            cur_shot = k
        s = SHOTS[k]
        local = int(round((t - s['t0']) * FPS))
        rgb = readers[k].frame(local)
        if rgb is None:
            rgb = readers[k].frame(0)
        # 叠化：从本镜头起点起 td 帧，与上一镜头尾部混合
        if k > 0 and local < td_frames:
            prev = readers[k - 1]
            pf = prev.frame(max(0, prev.n - td_frames + local))
            if pf is not None:
                w = smooth((local + 1) / (td_frames + 1))
                rgb = (pf.astype(np.float32) * (1 - w) + rgb.astype(np.float32) * w).astype(np.uint8)
        big = cv2.resize(rgb, (W, H), interpolation=cv2.INTER_CUBIC)
        lyrics.overlay(big, t)
        lyrics.cards(big, t)
        # 片头淡入 / 片尾淡出
        if t < 0.40:
            big = (big.astype(np.float32) * smooth(t / 0.40)).astype(np.uint8)
        elif t > DUR - 1.20:
            big = (big.astype(np.float32) * smooth((DUR - t) / 1.20)).astype(np.uint8)
        proc.stdin.write(big.tobytes())
        if fi % 600 == 0:
            print(f'  compose {t:.1f}/{DUR:.1f}s  ({time.time()-t0:.0f}s)', flush=True)
    proc.stdin.close()
    err = proc.stderr.read().decode('utf-8', 'ignore')
    ret = proc.wait()
    for r in readers:
        r.release()
    if ret != 0:
        raise RuntimeError('ffmpeg compose failed:\n' + err[-2000:])
    print('composed', out_mp4, round(os.path.getsize(out_mp4)/1024/1024, 2), 'MB',
          f'({time.time()-t0:.1f}s)', flush=True)


def chorus_cut(full_mp4, out_mp4):
    # Chorus 1 完整段 31.32–64.80
    cmd = [FF, '-y', '-v', 'error', '-ss', '31.32', '-t', '33.48', '-i', full_mp4,
           '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p',
           '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', out_mp4]
    subprocess.run(cmd, check=True)
    print('chorus cut', out_mp4, round(os.path.getsize(out_mp4)/1024/1024, 2), 'MB', flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--clips-dir', default='/root/.codebuddy/artifact/2f8a7d30-9c21-4f0b-1da9-ac667a3f0000/clips_v4')
    ap.add_argument('--out', default=os.path.join(ROOT, '水泥季节_ConcreteSeason_全曲.mp4'))
    ap.add_argument('--chorus', default=os.path.join(ROOT, '水泥季节_ConcreteSeason_副歌短版.mp4'))
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    t0 = time.time()
    render_clips(a.clips_dir, force=a.force)
    compose(a.clips_dir, a.out)
    chorus_cut(a.out, a.chorus)
    print('ALL DONE', f'{time.time()-t0:.1f}s', flush=True)
