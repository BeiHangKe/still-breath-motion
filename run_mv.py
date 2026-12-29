#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""《水泥季节》MV 统一入口：定位项目目录 → 同步 skill 脚本到项目 → 执行命令。

用法：
  python3 run_mv.py <command> [args...]

命令：
  locate       打印探测到的项目目录
  sync         仅把 skill 里的脚本/锚点同步到项目目录
  layers       构建分层（可追加 --frames F03 F09）
  qa           40 帧分层质检，输出 layers/qa_report.json
  check        渲染前场景自检（可追加 --frames F03）
  full         全曲合片（全曲 MP4 + 副歌短版）
  editor       生成手机端歌词时间轴编辑器 HTML
  anchor       打印当前锚点/歌词/镜头统计

项目定位优先级：
  1) 环境变量 MV_PROJECT
  2) 当前工作目录及其一级子目录中含 handoff/audio/shots.json 者
  3) /workspace/concrete-season
  4) 与 skill 同级的 concrete-season
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_DIR = SKILL_DIR

# 这些文件由 skill 统一维护，执行前同步覆盖到项目目录
MANAGED = [
    'build_layers.py', 'breath_scene4.py', 'render_full.py', 'qa_layers.py',
    'check_scene.py', 'breath_pipeline.py', 'breath_anchors.json',
    'make_mobile_timeline.py',
]


def find_project():
    env = os.environ.get('MV_PROJECT')
    if env and os.path.isdir(os.path.join(env, 'handoff', 'audio')):
        return os.path.abspath(env)
    cwd = os.getcwd()
    candidates = [cwd] + [os.path.join(cwd, d) for d in sorted(os.listdir(cwd))
                          if os.path.isdir(os.path.join(cwd, d))]
    candidates += ['/workspace/concrete-season',
                   os.path.join(os.path.dirname(SKILL_DIR), 'concrete-season')]
    for c in candidates:
        if os.path.isfile(os.path.join(c, 'handoff', 'audio', 'shots.json')):
            return os.path.abspath(c)
    raise RuntimeError('未找到 MV 项目目录；请设置 MV_PROJECT=/path/to/concrete-season')


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def sync_to_project(project, quiet=False):
    changed = []
    for name in MANAGED:
        src = os.path.join(SCRIPT_DIR, name)
        dst = os.path.join(project, name)
        if not os.path.isfile(src):
            continue
        if not os.path.isfile(dst) or md5(src) != md5(dst):
            shutil.copy2(src, dst)
            changed.append(name)
    if not quiet:
        print('[sync] 项目:', project)
        print('[sync] 更新:', ', '.join(changed) if changed else '无（已一致）')
    return changed


def run(project, argv):
    cmd = argv[0]
    rest = argv[1:]
    if cmd == 'locate':
        print(project)
        return 0
    if cmd == 'sync':
        sync_to_project(project)
        return 0
    if cmd == 'anchor':
        a = json.load(open(os.path.join(project, 'breath_anchors.json')))
        s = json.load(open(os.path.join(project, 'handoff', 'audio', 'shots.json')))
        r = json.load(open(os.path.join(project, 'handoff', 'audio', 'rows.json')))
        print('anchors:', len(a), 'shots:', len(s), 'rows:', len(r))
        print('rows first/last:', r[0]['zh'], '|', r[-1]['zh'])
        print('last shot:', s[-1]['p'], s[-1]['t1'])
        return 0
    if cmd not in ('layers', 'qa', 'check', 'full', 'editor'):
        print('未知命令:', cmd, file=sys.stderr)
        return 2
    sync_to_project(project, quiet=True)
    script = {'layers': 'build_layers.py', 'qa': 'qa_layers.py',
              'check': 'check_scene.py', 'full': 'render_full.py',
              'editor': 'make_mobile_timeline.py'}[cmd]
    env = os.environ.copy()
    env['MV_PROJECT'] = project
    return subprocess.call([sys.executable, os.path.join(project, script)] + rest, cwd=project, env=env)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    try:
        proj = find_project()
        sys.exit(run(proj, sys.argv[1:]))
    except Exception as exc:
        print('ERROR:', exc, file=sys.stderr)
        sys.exit(1)
