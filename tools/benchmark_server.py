#!/usr/bin/env python3
"""Measure a private AOD server on Linux. Run ./compile.sh first for --smoke or --burst.

Example: taskset -c 0 python3 tools/benchmark_server.py --small-server --smoke
Compare with the same command using --root /path/to/baseline and no --small-server.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import runpy
import select
import signal
import socket
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
QUERIES = ('', 'status=FAULT', 'group=trash_rl&predicate=inv3', 'basis=REVISED',
           'q=%2359861', 'q=Teacher', 'q=NoSuchWord', 'q=class')


def processes(pid):
    # HTTP handler threads launch the JVMs. A thread can exit during sampling.
    children = set()
    proc = Path('/proc') / str(pid)
    for path in proc.glob('task/*/children'):
        try:
            children.update(path.read_text().split())
        except (FileNotFoundError, ProcessLookupError):
            pass
    return [proc, *(Path('/proc') / child for child in children)]


def cpu_seconds(pid):
    # /proc stat fields 14–17 count user and system ticks, including reaped
    # children. Add the still-live JVMs separately. Exclude the HTTP clients.
    ticks = 0
    for process in processes(pid):
        fields = (process/'stat').read_text().rsplit(')', 1)[1].split()
        ticks += sum(map(int, fields[11:15]))
    return ticks / os.sysconf('SC_CLK_TCK')


def rss_mib(pid):
    total = 0
    for process in processes(pid):
        try:
            for line in (process/'status').read_text().splitlines():
                if line.startswith('VmRSS:'):
                    total += int(line.split()[1])
                    break
        except (FileNotFoundError, ProcessLookupError):
            pass
    return round(total / 1024, 1)


def searches(port):
    digest = sha256()
    first, medians = {}, {}
    for query in QUERIES:
        times = []
        for n in range(15):
            start = monotonic()
            with closing(HTTPConnection('127.0.0.1', port, timeout=30)) as conn:
                conn.request('GET', f'/api/search?{query}&page={n % 3}')
                reply = conn.getresponse()
                data = reply.read()
                if reply.status != 200:
                    raise RuntimeError(f'Search returned HTTP {reply.status}')
            times.append((monotonic() - start) * 1000)
            digest.update(data)
        first[query or 'all'] = round(times[0], 3)
        medians[query or 'all'] = round(median(times[1:]), 3)
    return dict(first_search_ms=first, repeat_search_median_ms=medians,
                search_sha256=digest.hexdigest())


def burst(pid, port):
    """Start each group of four POSTs together. Keep response order fixed."""
    def api(path, data=None):
        with closing(HTTPConnection('127.0.0.1', port, timeout=90)) as conn:
            body = json.dumps(data) if data else None
            conn.request('POST' if data else 'GET', '/api/'+path, body, {'Content-Type': 'application/json'})
            reply = conn.getresponse()
            payload = json.loads(reply.read())
            if reply.status != 200:
                raise RuntimeError(f'{path} returned HTTP {reply.status}: {payload}')
            return payload

    def analysis(i, mode='aod'):
        return dict(id=i, mode=mode, edited=api(f'case?id={i}')['edited'])

    repeated = [analysis(59861), analysis(6), analysis(52568), analysis(59861, 'studio')]
    distinct = [analysis(i) for i in (515, 22385, 25328, 58227)]
    # The worked pair "some File & Trash" and "some File -> Trash" agrees
    # within bounds, so no solver-dependent witness ordering enters the digest.
    check = dict(id=59861, mode='aod', indices=[13, 14])
    barrier = threading.Barrier(4, timeout=10)

    def post(data):
        barrier.wait()
        return api('check' if 'indices' in data else 'analyze', data)

    replies = []
    start_cpu, start = cpu_seconds(pid), monotonic()
    with ThreadPoolExecutor(4) as clients:
        for request in repeated:
            replies.extend(clients.map(post, [request]*4))
        replies.extend(clients.map(post, distinct))
        for _ in range(2):
            replies.extend(clients.map(post, [check]*4))
    elapsed, cpu = monotonic() - start, cpu_seconds(pid) - start_cpu
    if any(r['result'] != 'equivalent' for r in replies[-8:]):
        raise RuntimeError('Unexpected bounded result for #59861')
    return dict(burst_requests=len(replies), burst_s=round(elapsed, 3), burst_cpu_s=round(cpu, 3),
                burst_sha256=sha256(json.dumps(replies, sort_keys=True).encode()).hexdigest())


def smoke(root, pid, port, tmp):
    output = tmp/'smoke.json'
    start_cpu, start = cpu_seconds(pid), monotonic()
    subprocess.run([sys.executable, '-B', 'tools/smoke.py', '--port', str(port),
                    '--output', output], cwd=root, env=dict(os.environ, no_proxy='*'),
                   check=True, stdout=subprocess.DEVNULL)
    seconds, cpu = monotonic() - start, cpu_seconds(pid) - start_cpu
    report = json.loads(output.read_bytes())
    if report != json.loads((root/'data/smoke.json').read_bytes()):
        raise RuntimeError('The API sample differs from data/smoke.json')
    with redirect_stdout(sys.stderr):
        exercise = runpy.run_path(str(root/'tests/package_smoke.py'))['exercise']
        start = monotonic()
        exercise(port)
    return dict(smoke_s=round(seconds, 3), smoke_cpu_s=round(cpu, 3),
                passed=report['passed'], cases=report['cases'],
                smoke_sha256=sha256(output.read_bytes()).hexdigest(),
                three_menus_s=round(monotonic() - start, 3))


def measure(args, tmp):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    command = [sys.executable, '-B', 'server.py', '--config', 'aod.config.example.json',
               '--port', str(port)]
    if args.small_server:
        command.append('--small-server=burst' if args.small_server == 'burst' else '--small-server')
    env = dict(os.environ, JAVA_TOOL_OPTIONS=f'-Djava.io.tmpdir="{tmp}"', PYTHONHASHSEED='0')
    for name in ('_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS'):
        env.pop(name, None)
    done = threading.Event()
    peak = 0

    def sample():
        nonlocal peak
        while not done.wait(0.05):
            peak = max(peak, rss_mib(app.pid))

    start = monotonic()
    with subprocess.Popen(command, cwd=args.root, env=env, stdout=subprocess.PIPE,
                          start_new_session=True) as app:
        monitor = threading.Thread(target=sample)
        monitor.start()
        try:
            if not select.select([app.stdout], [], [], 90)[0] or not app.stdout.readline().startswith(b'Loaded '):
                raise RuntimeError('Server failed to start')
            result = dict(small_server=bool(args.small_server), profile=args.small_server or 'standard',
                          ready_s=round(monotonic() - start, 3),
                          ready_rss_mib=rss_mib(app.pid))
            result.update(searches(port))
            if args.burst:
                result.update(burst(app.pid, port))
            if args.smoke:
                result.update(smoke(args.root, app.pid, port, tmp))
                if args.repeat_smoke:
                    result['warm_smoke'] = smoke(args.root, app.pid, port, tmp)
            done.set()
            monitor.join()
            return dict(result, peak_rss_mib=max(peak, result['ready_rss_mib'], rss_mib(app.pid)),
                        temp_als_files=sum(1 for _ in tmp.rglob('*.als')))
        finally:
            done.set()
            app.send_signal(signal.SIGINT)
            try:
                app.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(app.pid, signal.SIGKILL)
            monitor.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT, help='Source checkout to measure')
    parser.add_argument('--small-server', nargs='?', const='steady', choices=('steady','burst'),
                        help='Measure the selected small-server profile')
    parser.add_argument('--burst', action='store_true', help='Run seven waves of four concurrent solver requests')
    parser.add_argument('--smoke', action='store_true', help='Also run the API sample and all three menus')
    parser.add_argument('--repeat-smoke', action='store_true', help='Repeat --smoke on the same warm worker')
    args = parser.parse_args()
    if args.repeat_smoke and not args.smoke:
        parser.error('--repeat-smoke requires --smoke')
    if not sys.platform.startswith('linux'):
        parser.error('This benchmark reads Linux /proc')
    if (args.smoke or args.burst) and not (args.root/'.cache/classes/Evaluate.class').is_file():
        parser.error('Run ./compile.sh in the measured checkout before --smoke or --burst')
    with TemporaryDirectory(prefix='aod-bench-') as directory:
        print(json.dumps(measure(args, Path(directory)), indent=2))
