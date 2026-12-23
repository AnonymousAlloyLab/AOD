"""Exercise the native AOD launcher directly from a mounted macOS disk image."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import platform
import select
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
from package_smoke import bundled_env, check_files, exercise, require


def snapshot(app):
    files = {}
    for path in app.rglob('*'):
        require(path.suffix.lower() not in ('.p8', '.p12', '.keychain', '.keychain-db'),
                'Signing material in application')
        st = path.lstat()
        files[path.relative_to(app)] = st.st_mode, st.st_size, st.st_mtime_ns
    return files


@contextmanager
def launch(executable, mode, port, cwd, env):
    with subprocess.Popen([executable, mode, '--port', str(port)], cwd=cwd, env=env,
                          start_new_session=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    raise


def test_launcher(executable, cwd, env):
    with socket.create_server(('127.0.0.1', 0)) as sock:
        port = sock.getsockname()[1]
    with launch(executable, '--smoke-test', port, cwd, env) as smoke:
        require(smoke.wait(timeout=90) == 0, 'Native launch or shutdown failed')

    # Reusing the same port verifies that the first process stopped its server.
    with launch(executable, '--headless', port, cwd, env) as app:
        ready, _, _ = select.select([app.stdout], [], [], 90)
        expected = f'AOD ready at http://127.0.0.1:{port}/'
        require(ready and app.stdout.readline().decode().strip() == expected,
                'Native launcher did not confirm the selected port')
        # Even a healthy AOD service on that port belongs to another launcher.
        with launch(executable, '--smoke-test', port, cwd, env) as duplicate:
            require(duplicate.wait(timeout=90) > 0, 'Expected a clean refusal on a busy port')
        exercise(port)
        require(app.poll() is None, 'Launcher exited before shutdown')
    require(app.returncode == 0, 'Native launcher failed to shut down cleanly')
    with socket.create_server(('127.0.0.1', port)):
        print('Native launcher released the port after exercising all three repair menus.')


def verify(app, arch):
    cpu = {'arm64': 'arm64', 'x64': 'x86_64'}[arch]
    require(sys.platform == 'darwin' and platform.machine() == cpu, 'Wrong Mac host')
    executable = app/'Contents/MacOS/AOD'
    require(subprocess.check_output(['/usr/bin/lipo', '-archs', executable],
                                    text=True).split() == [cpu], 'Wrong launcher architecture')
    root = app/'Contents/Resources/AOD'
    before = snapshot(app)
    check_files(root)
    require((root/'aod.config.example.json').read_bytes() ==
            (TESTS.parent/'aod.config.example.json').read_bytes(), 'Unexpected configuration')
    for notice in ('licenses/LICENSE.cpython.txt', 'licenses/SOURCES.txt',
                   'java/Contents/Home/legal/java.base/LICENSE'):
        require((root/'runtime'/notice).stat().st_size > 0, 'Missing runtime notice: '+notice)
    with TemporaryDirectory(prefix='AOD test π ') as cwd:
        test_launcher(executable, cwd, bundled_env(root, cwd))
    require(before == snapshot(app), 'Running AOD modified the app bundle')
    print('Native macOS package checks passed on', cpu)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('--arch', choices=('arm64', 'x64'), required=True)
    args = parser.parse_args()
    verify(args.app.resolve(), args.arch)
