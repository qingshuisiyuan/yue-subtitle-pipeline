# -*- coding: utf-8 -*-
"""P2: 单一起点运行器（替代每集 run_*.py 复制粘贴）。
用法: python eprun.py <tag> <step> [extra]
  steps: fuse | win | skip | triage | truth | final | ass | build | deliver | lint
所有子进程统一 UTF-8 解码，视频路径由 tag 自动推导。
"""
import os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = sys.executable
WORK = os.path.join(ROOT, '港剧工作区')
TAG = sys.argv[1]; STEP = sys.argv[2]
TV = os.path.join(ROOT, '_work', 'tv')
sys.path.insert(0, TV)
import src_config as CFG
VIDEO = CFG.video_for(TAG)
SUBTOP = CFG.subt_for(TAG)
W, H = CFG.wh_for(TAG)
D = os.path.join(WORK, TAG)

def run(cmd, quiet=False, stream=False):
    """统一子进程执行。stream=True 时实时转发每行输出（长步骤必用，避免看起来卡死）。"""
    print('$ ' + ' '.join(str(c) for c in cmd[:4]) + (' …' if len(cmd)>4 else ''), flush=True)
    argv = [PY] + [str(c) for c in cmd]
    if stream:
        p = subprocess.Popen(argv, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', errors='ignore', bufsize=1)
        lines = []
        for ln in p.stdout:
            lines.append(ln)
            print(ln.rstrip(), flush=True)
        p.wait()
        if p.returncode:
            sys.exit(p.returncode)
        return ''.join(lines)
    r = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='ignore')
    out = (r.stdout or '').strip()
    if not quiet: print(out[-2200:], flush=True)
    if r.returncode:
        print((r.stderr or '')[-1200:], flush=True); sys.exit(r.returncode)
    return out

if STEP == 'fuse':
    run([os.path.join(ROOT,'tv_fuse.py'), TAG]); run([os.path.join(ROOT,'ocr2yue.py'), TAG])
elif STEP == 'win':
    out = run([os.path.join(TV,'gen_wins.py'), TAG])
    wins = re.findall(r'^([\d.]+)-([\d.]+)\s', out, re.M)
    wins = [f'{a}-{b}' for a,b in wins]
    print(f'区间 {len(wins)} 个', flush=True)
    run([os.path.join(ROOT,'tv_asr_win.py'), VIDEO, TAG] + wins, stream=True)  # ASR 慢，实时显示逐窗进度
    run([os.path.join(ROOT,'revise.py'), TAG, '--win']); run([os.path.join(ROOT,'prep_evidence.py'), TAG])
elif STEP == 'skip':
    run([os.path.join(TV,'detect_skip.py'), TAG])
elif STEP == 'triage':
    extra = sys.argv[3:]
    run([os.path.join(TV,'triage.py'), TAG] + extra)
    ids = open(os.path.join(D,'look_lines.txt'), encoding='utf-8').read().split()
    # 拼图阶段（抽帧+PIL 合成）可达数十秒且 CPU 占用低，静默会像卡死。
    # 直接继承终端输出，让 sweep 的进度实时可见。
    print(f'$ sweep_frames.py {TAG}（{len(ids)} 帧，拼图中）', flush=True)
    rc = subprocess.run([PY, os.path.join(TV, 'sweep_frames.py'), TAG] + ids, cwd=ROOT).returncode
    if rc:
        sys.exit(rc)
    print(f'scan 图已生成 {len(ids)} 行', flush=True)
elif STEP == 'truth':
    n = sys.argv[3] if len(sys.argv) > 3 else '4'
    run([os.path.join(TV,'merge_truth.py'), TAG, n])
    run([os.path.join(TV,'check_truth.py'), TAG])
    run([os.path.join(TV,'split_suspicion.py'), TAG, n])
    run([os.path.join(TV,'select_zoom_v2.py'), TAG, '30'])
    run([os.path.join(TV,'make_judge_input.py'), TAG])
    run([os.path.join(TV,'split_judge.py'), TAG, n])
    run([os.path.join(TV,'make_fix0.py'), TAG])
elif STEP == 'final':
    run([os.path.join(ROOT,'apply_fix.py'), TAG])
    run([os.path.join(ROOT,'annotate.py'), TAG])
    run([os.path.join(ROOT,'tv_check.py'), TAG, '--video', VIDEO], quiet=True)
    run([os.path.join(ROOT,'audit_final.py'), TAG], quiet=True)
    run([os.path.join(TV,'check_truth.py'), TAG, '--fix'])
    run([os.path.join(ROOT,'final_lint.py'), TAG])
    run([os.path.join(ROOT,'tv_ass.py'), TAG, '--sub-top', str(SUBTOP), '--w', str(W), '--h', str(H)])
elif STEP == 'ass':
    run([os.path.join(ROOT,'tv_ass.py'), TAG, '--sub-top', str(SUBTOP), '--w', str(W), '--h', str(H)])
elif STEP == 'build':
    # 两版压制可达十几分钟：直接继承终端输出（不经 run 的 capture_output），
    # 让 ffmpeg -stats 的进度实时显示，否则看起来像卡死会被手动结束。
    print('$ tv_build.py ' + TAG + '（压制中，实时显示进度）', flush=True)
    rc = subprocess.run([PY, os.path.join(ROOT, 'tv_build.py'), TAG, '--video', VIDEO], cwd=ROOT).returncode
    if rc:
        sys.exit(rc)
elif STEP == 'deliver':
    run([os.path.join(TV,'deliver.py'), TAG])
elif STEP == 'lint':
    run([os.path.join(ROOT,'final_lint.py'), TAG])
else:
    sys.exit('未知 step: ' + STEP)
print('STEP DONE:', STEP, flush=True)
