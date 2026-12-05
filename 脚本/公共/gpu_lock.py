# -*- coding: utf-8 -*-
"""跨 agent GPU 互斥锁（真锁 + 显存/利用率实测 + 进程识别 + 心跳防僵死）。

用法（叶子脚本里包住 GPU 段）：
    from gpu_lock import gpu_lock
    with gpu_lock('外08', need_mb=5500, note='ASR'):
        run_asr()

五重判据（全部满足才开工）：
  1. 原子锁 `港剧工作区/.gpu.lock`（O_EXCL）——同一时刻只有一个 GPU 任务
  2. `nvidia-smi` 显存：free_mb >= need_mb
  3. 进程扫描：没有别的 python/ffmpeg 在跑本项目的 GPU 脚本
  4. 残留占用：used_mb - 桌面基线 <= RESIDUAL_MB（兜住内联 python / notebook 等认不出进程的情况）
  5. GPU 利用率：util < 90%（有人在小显存高算力占用时也让路）

防僵死：
  - 持锁期间每 20s 刷新锁文件 mtime（心跳）
  - 等待方发现心跳停了 >180s 且进程还在 → 判定僵死，抢占并记日志

环境变量：
  GPU_LOCK=0             禁用本锁（应急）
  GPU_LOCK_TIMEOUT=3600  最长等待秒数
  GPU_LOCK_POLL=5        轮询间隔秒
  GPU_LOCK_NEED_MB       覆盖调用方传入的 need_mb
  GPU_LOCK_DEVICE=0      多卡时选第几张
  GPU_LOCK_BASELINE=1500 桌面空闲基线（MB）
  GPU_LOCK_RESIDUAL=1200 允许的额外残留占用（MB）
  GPU_LOCK_UTIL=90       利用率阈值（%）
"""
import json
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORK = os.path.join(ROOT, '港剧工作区')
LOCK = os.path.join(WORK, '.gpu.lock')
MD = os.path.join(WORK, 'GPU占用.md')
LOGDIR = os.path.join(WORK, 'logs')
TMP = os.path.join(WORK, 'tmp')

# 只认「会吃 GPU 的脚本名」，避免把 final_lint/annotate 这类 CPU 任务误判成占卡
GPU_SCRIPTS = ('tv_ocr.py', 'tv_asr.py', 'tv_asr_win.py', 'auto_sub.py',
               'tv_build.py', 'burn3.py', 'probe.py', 'asr_ab_eval.py')
# 项目识别特征：默认取仓库目录名（可用 GPU_LOCK_PROJ 覆盖），加上工作区/脚本路径
PROJ_NAME = os.environ.get('GPU_LOCK_PROJ', os.path.basename(ROOT))
PROJ_HINT = (PROJ_NAME, '港剧工作区',
             '脚本/粤字链', '脚本\\粤字链', '脚本/中字链', '脚本\\中字链')

BASELINE_MB = int(os.environ.get('GPU_LOCK_BASELINE', 1500))
RESIDUAL_MB = int(os.environ.get('GPU_LOCK_RESIDUAL', 1200))
UTIL_MAX = int(os.environ.get('GPU_LOCK_UTIL', 90))
HEARTBEAT_STALE = 180          # 心跳停这么久判定僵死
_PREEMPTED = set()             # 已判定僵死并抢占的 PID，后续不再当外部任务等
QUIESCE_SEC = float(os.environ.get('GPU_LOCK_QUIESCE', 8))   # 开工前观察文件是否在变的窗口秒数
WATCH_SKIP = {'GPU占用.md', '.gpu.lock'}
WATCH_SKIP_DIRS = {'models', 'logs'}


def _iter_watch_files():
    """列出「任务产物」文件：港剧工作区/<tag>/ 和 tmp/ 下的数据文件。

    排除 models/logs/GPU占用.md/锁文件，避免把模型、日志、锁本身算成任务活动。
    """
    out = []
    try:
        for name in os.listdir(WORK):
            d = os.path.join(WORK, name)
            if not os.path.isdir(d) or name in WATCH_SKIP_DIRS:
                continue
            for fn in os.listdir(d):
                if fn in WATCH_SKIP:
                    continue
                fp = os.path.join(d, fn)
                if os.path.isfile(fp):
                    out.append(fp)
    except OSError:
        pass
    return out


def _snapshot():
    snap = {}
    for p in _iter_watch_files():
        try:
            st = os.stat(p)
            snap[p] = (st.st_size, st.st_mtime)
        except OSError:
            pass
    return snap


def file_activity(window=None):
    """采样两次，看项目文件在这段时间里是否真的在变（= 有活的写入者）。

    返回 (changed, fresh, vanised)：变化的文件、新增、消失（相对路径）。
    两次采样能区分「刚写完」和「正在写」，避免把上一阶段的尾巴误判成并发。
    """
    w = QUIESCE_SEC if window is None else window
    a = _snapshot()
    time.sleep(w)
    b = _snapshot()
    changed = [p for p in b if p in a and a[p] != b[p]]
    fresh = [p for p in b if p not in a]
    gone = [p for p in a if p not in b]
    rel = lambda xs: [os.path.relpath(x, WORK) for x in xs]
    return rel(changed), rel(fresh), rel(gone)


def recent_file_changes(within=180):
    """最近 within 秒内被改过的任务文件，供 status 展示（不算「正在写」）。"""
    now = time.time()
    out = []
    for p in _iter_watch_files():
        try:
            age = now - os.path.getmtime(p)
        except OSError:
            continue
        if age < within:
            out.append((os.path.relpath(p, WORK), age, os.path.getsize(p)))
    return sorted(out, key=lambda x: x[1])

# 日志：按天分文件 + 保留 7 天 + 单日 1MB 上限（防止死循环写爆盘/爆上下文）
LOG_KEEP_DAYS = int(os.environ.get('GPU_LOCK_LOG_DAYS', 7))
LOG_MAX_BYTES = int(os.environ.get('GPU_LOCK_LOG_MAX', 1024 * 1024))
_last_prune = 0.0


class GpuBusyTimeout(RuntimeError):
    """等 GPU 超时。"""


def _enabled():
    return os.environ.get('GPU_LOCK', '1').strip() not in ('0', 'false', 'no')


def _log_path():
    return os.path.join(LOGDIR, f'gpu_lock-{time.strftime("%Y%m%d")}.log')


def _prune_logs():
    """删掉超过保留期的日志；每小时最多检查一次，避免每次写都扫目录。"""
    global _last_prune
    now = time.time()
    if now - _last_prune < 3600:
        return
    _last_prune = now
    try:
        cutoff = now - LOG_KEEP_DAYS * 86400
        for fn in os.listdir(LOGDIR):
            if fn.startswith('gpu_lock-') and fn.endswith('.log'):
                fp = os.path.join(LOGDIR, fn)
                if os.path.getmtime(fp) < cutoff:
                    os.remove(fp)
    except Exception:
        pass


def _log(msg):
    """留痕：谁在什么时候占/放/等了多久。按天轮转，自动限长。"""
    try:
        os.makedirs(LOGDIR, exist_ok=True)
        p = _log_path()
        fresh = not os.path.exists(p)
        header = ('# GPU 锁日志（自动生成；按天分文件，保留 %d 天，单日上限 %dKB）\n'
                  '# 要排查请跑 `python 脚本/公共/gpu_lock.py` 看摘要，不要全文读本文件。\n'
                  % (LOG_KEEP_DAYS, max(1, LOG_MAX_BYTES // 1024))).encode('utf-8')
        if not fresh and os.path.getsize(p) > LOG_MAX_BYTES:
            raw = open(p, 'rb').read()
            tail = raw[-(LOG_MAX_BYTES // 2):]
            nl = tail.find(b'\n')
            if nl > 0:
                tail = tail[nl + 1:]
            open(p, 'wb').write(header + '（超过单日上限，已截断只留后半）\n'.encode('utf-8') + tail)
            fresh = False
        with open(p, 'a', encoding='utf-8') as f:
            if fresh or os.path.getsize(p) == 0:
                f.write(header.decode('utf-8'))
            f.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} [{os.getpid()}] {msg}\n')
        _prune_logs()
    except Exception:
        pass


def _smi():
    """返回 (free_mb, used_mb, util_pct)，取不到时 (None, None, None)。"""
    try:
        dev = int(os.environ.get('GPU_LOCK_DEVICE', 0))
        out = subprocess.run(
            ['nvidia-smi', '--query-gpu=memory.used,memory.free,utilization.gpu',
             '--format=csv,noheader,nounits'],
            capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
        row = out[min(dev, len(out) - 1)]
        used, free, util = [int(x.strip()) for x in row.split(',')[:3]]
        return free, used, util
    except Exception:
        return None, None, None


def _smi_free_mb():
    """兼容旧调用：只取 (free, used)。"""
    free, used, _ = _smi()
    return free, used


def _my_tree():
    """自己的进程树 PID（本进程 + 所有祖先 + 所有后代），用于排除自己。"""
    pids = {os.getpid()}
    try:
        import psutil
        me = psutil.Process()
        for p in me.parents():
            pids.add(p.pid)
        for c in me.children(recursive=True):
            pids.add(c.pid)
    except Exception:
        pids.add(os.getppid())
    return pids


def _is_gpu_task(name, cmd):
    """命令行是否指向本项目的 GPU 活。"""
    low = name.lower()
    if low.startswith(('ffmpeg', 'ffprobe')):
        return any(k in cmd for k in PROJ_HINT)
    return any(k in cmd for k in GPU_SCRIPTS) and any(k in cmd for k in PROJ_HINT)


def external_tasks(exclude=()):
    """扫出「别的 agent 正在跑本项目 GPU 脚本」的进程，返回 [(pid, name, cmdline)]。"""
    mine = _my_tree()
    hits = []
    try:
        import psutil
    except Exception:
        return hits
    for p in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            if (p.info['pid'] in mine or p.info['pid'] in exclude
                    or p.info['pid'] in _PREEMPTED):
                continue
            name = (p.info['name'] or '').lower()
            if name not in ('python.exe', 'python3.exe', 'ffmpeg.exe', 'ffprobe.exe'):
                continue
            cmd = ' '.join(p.info['cmdline'] or [])
            if not cmd or not _is_gpu_task(name, cmd):
                continue
            hits.append((p.info['pid'], name, cmd[:120]))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return hits


def busy_reason(need_mb):
    """返回 (是否该等, 原因文字)。五重判据汇总，供 __enter__ 和 status 共用。"""
    free, used, util = _smi()
    others = external_tasks()
    if free is not None and free < need_mb:
        return True, f'显存不足（空闲{free}MB < 需{need_mb}MB）'
    if others:
        pid, _, cmd = others[0]
        return True, f'别的 agent 在跑：PID {pid} {cmd[-70:]}'
    if used is not None and used - BASELINE_MB > RESIDUAL_MB:
        return True, f'显存被其他程序占着（已用{used}MB，桌面基线约{BASELINE_MB}MB，阈值{RESIDUAL_MB}MB）'
    if util is not None and util >= UTIL_MAX:
        return True, f'GPU 利用率 {util}%（有未知计算任务在跑）'
    return False, f'空闲{free}MB 已用{used}MB util{util}%'


def _read_lock():
    try:
        return json.load(open(LOCK, encoding='utf-8'))
    except Exception:
        return None


def _write_md(state, tag='', note='', extra=''):
    os.makedirs(WORK, exist_ok=True)
    ts = time.strftime('%Y-%m-%d %H:%M:%S')
    if state == 'busy':
        free, used, util = _smi()
        body = (f'（占用中）{tag} · {note}\n\n'
                f'- 进程：PID {os.getpid()}\n- 开始：{ts}\n'
                f'- 显存：已用 {used}MB / 空闲 {free}MB / 利用率 {util}%\n'
                f'- 本文件由 `脚本/公共/gpu_lock.py` 自动维护，**不要手工改**。\n')
    else:
        body = (f'（空闲）{tag} · {note}\n\n'
                f'- 释放：{ts}\n- 本文件由 `脚本/公共/gpu_lock.py` 自动维护，**不要手工改**。\n'
                f'- 互斥已自动化（锁+显存+进程+心跳），无需人工占位。{extra}\n')
    try:
        open(MD, 'w', encoding='utf-8').write(body)
    except Exception:
        pass


def _holder_alive(info):
    """持有者是否还活着（PID 存在且确实是本项目进程）。"""
    if not info or not info.get('pid'):
        return False
    try:
        import psutil
        p = psutil.Process(info['pid'])
        cmd = ' '.join(p.cmdline() or [])
        return any(k in cmd for k in PROJ_HINT) or 'gpu_lock' in cmd
    except Exception:
        return False


def _try_acquire(tag, need_mb, note):
    """尝试原子建锁。成功返回 True。"""
    os.makedirs(WORK, exist_ok=True)
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        info = _read_lock()
        if info and info.get('pid'):
            if not _holder_alive(info):
                _log(f'清理失效锁（PID {info.get("pid")} 已不在）tag={info.get("tag")}')
                print(f'[gpu_lock] 清理失效锁（PID {info["pid"]} 已不在）', flush=True)
                try:
                    os.remove(LOCK)
                except OSError:
                    pass
                return _try_acquire(tag, need_mb, note)
            # 心跳检查：进程活着但锁文件长时间没刷新 = 卡死
            try:
                age = time.time() - os.path.getmtime(LOCK)
            except OSError:
                age = 0
            if age > HEARTBEAT_STALE:
                _PREEMPTED.add(info.get('pid'))
                _log(f'抢占僵死锁（PID {info.get("pid")} 心跳停 {age:.0f}s）tag={info.get("tag")}')
                print(f'[gpu_lock] 锁心跳停了 {age:.0f}s（PID {info["pid"]} 可能卡死），抢占', flush=True)
                try:
                    os.remove(LOCK)
                except OSError:
                    pass
                return _try_acquire(tag, need_mb, note)
        elif info is None:
            # 锁文件刚建但内容还没落盘（并发窗口 <1s）：不要误删，等下一轮
            try:
                age = time.time() - os.path.getmtime(LOCK)
            except OSError:
                age = 999
            if age > 5:
                try:
                    os.remove(LOCK)
                except OSError:
                    pass
                return _try_acquire(tag, need_mb, note)
        return False
    else:
        os.write(fd, json.dumps({
            'pid': os.getpid(), 'tag': tag, 'need_mb': need_mb, 'note': note,
            'started': time.strftime('%Y-%m-%d %H:%M:%S'),
        }, ensure_ascii=False).encode('utf-8'))
        os.close(fd)
        _log(f'拿到锁 tag={tag} need={need_mb}MB note={note}')
        return True


def _release():
    try:
        info = _read_lock()
        if info and info.get('pid') == os.getpid():
            os.remove(LOCK)
            _log(f'释放锁 tag={info.get("tag")}')
    except OSError:
        pass


class gpu_lock:
    """上下文管理器：排队拿锁 → 持锁等资源 → 心跳保活 → 释放。"""

    def __init__(self, tag='', need_mb=5500, note='', timeout=None, poll=None):
        self.tag = tag
        self.need_mb = int(os.environ.get('GPU_LOCK_NEED_MB', need_mb))
        self.note = note
        self.timeout = int(os.environ.get('GPU_LOCK_TIMEOUT', timeout or 3600))
        self.poll = int(os.environ.get('GPU_LOCK_POLL', poll or 5))
        self._stop = threading.Event()
        self._hb = None

    def _heartbeat(self):
        while not self._stop.is_set():
            try:
                os.utime(LOCK, None)
            except OSError:
                pass
            self._stop.wait(20)

    def __enter__(self):
        if not _enabled():
            print('[gpu_lock] GPU_LOCK=0，跳过互斥', flush=True)
            _log(f'GPU_LOCK=0 跳过互斥 tag={self.tag}')
            return self
        t0 = time.time()
        announced = False
        why = ''

        while True:      # 外层：拿锁 → 等资源 → 查文件活动 → 通过才开工
            # 第一步：排队拿锁（拿到后一直持有，避免多人反复抢放）
            while not _try_acquire(self.tag, self.need_mb, self.note):
                info = _read_lock() or {}
                if not announced:
                    who = f'{info.get("tag", "?")} PID {info.get("pid", "?")} 起于 {info.get("started", "?")}'
                    print(f'[gpu_lock] 等锁：{who}（每 {self.poll}s 重试，最长 {self.timeout}s）', flush=True)
                    _log(f'开始等锁 tag={self.tag} 持有者={who}')
                    announced = True
                if time.time() - t0 > self.timeout:
                    free, used, util = _smi()
                    raise GpuBusyTimeout(
                        f'等锁超过 {self.timeout}s。当前 空闲{free}MB/已用{used}MB/util{util}%，持有者 {info}。'
                        f'可设 GPU_LOCK=0 强制跳过（自行确认无人占用）。')
                time.sleep(self.poll)

            # 第二步：持锁等资源（五重判据）
            last_note = 0
            while True:
                should_wait, why = busy_reason(self.need_mb)
                if not should_wait:
                    break
                if time.time() - t0 > self.timeout:
                    _release()
                    raise GpuBusyTimeout(
                        f'持锁等待资源超过 {self.timeout}s：{why}。可设 GPU_LOCK=0 强制跳过。')
                if time.time() - last_note > 30:
                    print(f'[gpu_lock] 已拿锁，等资源：{why}', flush=True)
                    _log(f'等资源 tag={self.tag} 原因={why}')
                    last_note = time.time()
                time.sleep(self.poll)

            # 第三步：文件静默期——抓「不占 GPU 但正在写本片数据」的 CPU 阶段任务
            if QUIESCE_SEC > 0:
                ch, fr, go = file_activity()
                if ch or fr or go:
                    sample = (ch + fr + go)[:3]
                    msg = f'项目文件正在变化（{", ".join(sample)}），可能有另一个 agent 在跑本片'
                    print(f'[gpu_lock] {msg}；让出锁，{self.poll}s 后再试', flush=True)
                    _log(f'让锁 tag={self.tag} 原因={msg}')
                    _release()
                    if time.time() - t0 > self.timeout:
                        raise GpuBusyTimeout(f'文件活动持续 {self.timeout}s 不停：{msg}。')
                    time.sleep(self.poll)
                    announced = False
                    continue
            break

        # 第四步：启动心跳，开工
        self._hb = threading.Thread(target=self._heartbeat, daemon=True)
        self._hb.start()
        _write_md('busy', self.tag, self.note)
        free, used, util = _smi()
        msg = (f'[gpu_lock] 已获得（空闲{free}MB / 已用{used}MB / util{util}%，'
               f'需{self.need_mb}MB，排队{time.time()-t0:.0f}s）')
        print(msg, flush=True)
        _log(f'开工 tag={self.tag} note={self.note} 排队{time.time()-t0:.0f}s {why}')
        return self

    def __exit__(self, exc_type, exc, tb):
        if _enabled():
            self._stop.set()
            if self._hb:
                self._hb.join(timeout=1)
            _release()
            # 脚本常用 sys.exit(main()) 正常收尾：SystemExit(0/None) 不是异常，
            # 只有非零退出码或其它异常才记「异常退出」（2026-12-05 修）。
            normal_exit = (exc_type is None or
                           (exc_type is SystemExit and getattr(exc, 'code', 0) in (0, None)))
            tail = '' if normal_exit else f'（异常退出：{exc_type.__name__}）'
            _write_md('idle', self.tag, self.note, tail)
            print(f'[gpu_lock] 已释放（{self.tag}）{tail}', flush=True)
            _log(f'结束 tag={self.tag}{tail}')
        return False


def status():
    """给命令行用：打印当前 GPU/锁/等待原因。"""
    free, used, util = _smi()
    info = _read_lock()
    others = external_tasks()
    print(f'显存：已用 {used}MB / 空闲 {free}MB / 利用率 {util}%  （桌面基线约 {BASELINE_MB}MB）')
    print(f'锁：{info or "（无）"}')
    if info:
        try:
            age = time.time() - os.path.getmtime(LOCK)
            print(f'锁心跳：{age:.0f}s 前（>{HEARTBEAT_STALE}s 判定僵死）')
        except OSError:
            pass
    print(f'其他 agent 的本项目 GPU 进程：{len(others)} 个')
    for pid, name, cmd in others:
        print(f'  - PID {pid} {name}: {cmd}')
    recent = recent_file_changes(300)
    if recent:
        print(f'近 5 分钟有改动的任务文件（{len(recent)} 个，只说明"刚动过"，不等于正在写）：')
        for rel, age, size in recent[:6]:
            print(f'  - {rel}  {age:.0f}s 前  {size/1024:.0f}KB')
    else:
        print('近 5 分钟无任务文件改动')
    wait, why = busy_reason(int(os.environ.get('GPU_LOCK_NEED_MB', 5500)))
    print(f'\n若现在要跑 ASR(5500MB)：{"需要等 —— " + why if wait else "可以开工 —— " + why}')
    print(f'（开工前还会做 {QUIESCE_SEC:.0f}s 文件静默期检测，抓不住 GPU 的 CPU 阶段任务靠它）')
    logp = _log_path()
    if os.path.isfile(logp):
        lines = [ln for ln in open(logp, encoding='utf-8').read().splitlines()
                 if not ln.startswith('#')]
        print(f'\n今天最近 5 条锁日志（{os.path.basename(logp)}，共 {len(lines)} 条）：')
        for ln in lines[-5:]:
            print(' ', ln)


if __name__ == '__main__':
    status()
