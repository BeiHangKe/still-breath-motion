#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 skill 与工程文本同步到 GitHub 仓库 BeiHangKe/still-breath-motion，实现跨对话框 / 跨设备更新。

仓库根目录即技能本体；本地技能路径：~/.codebuddy/skills/still-breath-motion/

用法：
  python3 mv_sync.py status
  python3 mv_sync.py install        # 把当前目录安装为 WorkBuddy 全局技能
  python3 mv_sync.py push-skill     # 把本地 skill 推到 GitHub（跨设备备份/同步）
  python3 mv_sync.py pull-skill     # 从 GitHub 拉取 skill 覆盖本地（含安装到 ~/.codebuddy/skills）
  python3 mv_sync.py push-project   # 把当前工程文本（脚本/锚点/字幕）推到仓库 concrete-season/
  python3 mv_sync.py pull-project   # 从仓库拉取工程文本（不碰静帧/音频/成片等二进制）

说明：不上传图片、音频、layers/、成片等大二进制；那些走本地工作目录或压缩包 / Release。
认证：优先环境变量 GH_TOKEN，其次 `gh auth token`；浏览器授权网址 https://github.com/settings/tokens
（经典 token 只需勾 repo）。
"""
import os
import shutil
import subprocess
import sys
import tempfile

REPO = 'BeiHangKe/still-breath-motion'
SKILL_NAME = 'still-breath-motion'
LOCAL_SKILL = os.path.expanduser('~/.codebuddy/skills/' + SKILL_NAME)
REPO_SKILL = ''  # 仓库根目录即技能本体
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_TEXT = [
    'breath_anchors.json', 'build_layers.py', 'breath_scene4.py', 'render_full.py',
    'qa_layers.py', 'check_scene.py', 'breath_pipeline.py', 'make_mobile_timeline.py',
    'handoff/audio/rows.json', 'handoff/audio/shots.json',
    'SKILL.md', 'NEXT_AI_HANDOFF.md', '呼吸感动效流程.md',
]
SKILL_IGNORE = {'__pycache__', '.DS_Store', '.git'}


def project_dir():
    env = os.environ.get('MV_PROJECT')
    if env and os.path.isdir(os.path.join(env, 'handoff', 'audio')):
        return os.path.abspath(env)
    for c in ('/workspace/concrete-season', os.getcwd()):
        if os.path.isfile(os.path.join(c, 'handoff', 'audio', 'shots.json')):
            return os.path.abspath(c)
    raise RuntimeError('未找到项目目录，请设置 MV_PROJECT')


def token():
    t = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if not t:
        try:
            t = subprocess.check_output(['gh', 'auth', 'token'], text=True, stderr=subprocess.DEVNULL).strip()
        except Exception:
            t = ''
    if not t:
        raise RuntimeError('缺少 GitHub token：请设置 GH_TOKEN 或先运行 gh auth login'
                           '（授权网址 https://github.com/settings/tokens，经典 token 勾 repo）')
    return t


def _safe_git(cmd):
    """执行 git 命令，出错时洗掉命令行/输出中的 token，避免泄露。"""
    t = token()
    try:
        return subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True)
    except subprocess.CalledProcessError as e:
        msg = (e.output or '').replace(t, '***REDACTED***')
        raise RuntimeError('git 失败: ' + msg.strip()[-600:])


def clone(tmp):
    # 用带 token 的 URL 并禁用系统 credential.helper，避免重复 Authorization 头
    url = 'https://x-access-token:%s@github.com/%s.git' % (token(), REPO)
    _safe_git(['git', '-c', 'credential.helper=', 'clone', '--depth', '1', '-q', url, tmp])


def push(git_dir, msg):
    _safe_git(['git', '-C', git_dir, 'add', '-A'])
    r = subprocess.run(['git', '-C', git_dir, 'diff', '--cached', '--quiet'])
    if r.returncode == 0:
        print('[push] 无变更')
        return
    _safe_git(['git', '-C', git_dir, '-c', 'user.name=WorkBuddy',
               '-c', 'user.email=workbuddy@local', 'commit', '-q', '-m', msg])
    _safe_git(['git', '-C', git_dir, '-c', 'credential.helper=', 'push', '-q', 'origin', 'HEAD:main'])
    print('[push] 已推送到', REPO)


def copy_tree(src, dst):
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*SKILL_IGNORE))


def do_install():
    """把本技能仓库（不含 .git）安装为 WorkBuddy 全局技能。"""
    copy_tree(HERE, LOCAL_SKILL)
    print('[install] 已安装到', LOCAL_SKILL)


def do_push_skill():
    with tempfile.TemporaryDirectory(prefix='mv_skill_') as tmp:
        clone(tmp)
        dst = os.path.join(tmp, REPO_SKILL) if REPO_SKILL else tmp
        # 逐项覆盖，保留克隆出来的 .git 以便提交
        for name in os.listdir(HERE):
            if name in SKILL_IGNORE:
                continue
            s, d = os.path.join(HERE, name), os.path.join(dst, name)
            if os.path.isdir(s):
                copy_tree(s, d)
            else:
                shutil.copy2(s, d)
        push(tmp, 'sync: update still-breath-motion skill')


def do_pull_skill():
    with tempfile.TemporaryDirectory(prefix='mv_skill_') as tmp:
        clone(tmp)
        src = os.path.join(tmp, REPO_SKILL) if REPO_SKILL else tmp
        if not os.path.isfile(os.path.join(src, 'SKILL.md')):
            raise RuntimeError('仓库中没有 SKILL.md，无法作为技能同步')
        copy_tree(src, LOCAL_SKILL)
        print('[pull] skill 已更新:', LOCAL_SKILL)


def do_push_project():
    proj = project_dir()
    with tempfile.TemporaryDirectory(prefix='mv_proj_') as tmp:
        clone(tmp)
        n = 0
        for rel in PROJECT_TEXT:
            s = os.path.join(proj, rel)
            if not os.path.isfile(s):
                continue
            d = os.path.join(tmp, 'concrete-season', rel)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(s, d)
            n += 1
        push(tmp, 'sync: update concrete-season project state')
        print('[push] 已同步 %d 个工程文本文件' % n)


def do_pull_project():
    proj = project_dir()
    with tempfile.TemporaryDirectory(prefix='mv_proj_') as tmp:
        clone(tmp)
        n = 0
        for rel in PROJECT_TEXT:
            s = os.path.join(tmp, 'concrete-season', rel)
            if not os.path.isfile(s):
                continue
            d = os.path.join(proj, rel)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(s, d)
            n += 1
        print('[pull] 已更新 %d 个工程文本文件到 %s' % (n, proj))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if cmd == 'status':
        print('仓库:', REPO)
        print('本地 skill:', LOCAL_SKILL, '(', sum(len(f) for _, _, f in os.walk(LOCAL_SKILL)), 'files )')
        try:
            print('项目:', project_dir())
        except Exception as e:
            print('项目: 未找到')
        try:
            token()
            print('GitHub token: 已配置')
        except Exception as e:
            print('GitHub token: 未配置（', str(e).split('（')[0], '）')
    elif cmd == 'install':
        do_install()
    elif cmd == 'push-skill':
        do_push_skill()
    elif cmd == 'pull-skill':
        do_pull_skill()
    elif cmd == 'push-project':
        do_push_project()
    elif cmd == 'pull-project':
        do_pull_project()
    else:
        print(__doc__)
        sys.exit(1)
