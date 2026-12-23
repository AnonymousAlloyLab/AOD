"""Give the Windows JRE an ASCII path without moving the application."""
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import _winapi


def ascii_path(path):
    if str(path).isascii():
        return path
    short = ctypes.create_unicode_buffer(32768)
    count = ctypes.windll.kernel32.GetShortPathNameW(str(path), short, len(short))
    if 0 < count < len(short) and short.value.isascii():
        return Path(short.value)
    return None


@contextmanager
def java_home():
    # Temurin 17's Windows launcher looks up its own DLLs using the ANSI API.
    # On volumes without 8.3 names, use a temporary NTFS directory junction.
    home = Path(__file__).resolve().parent / 'runtime/java'
    short = ascii_path(home)
    if short:
        yield short
        return
    with TemporaryDirectory(prefix='aod-') as tmp:
        parent = ascii_path(Path(tmp))
        if not parent:
            raise SystemExit('Please extract AOD to an ASCII path such as C:\\Apps\\AOD.')
        alias = parent / 'jre'
        _winapi.CreateJunction(str(home), str(alias))
        try:
            yield alias
        finally:
            alias.rmdir()


if __name__ == '__main__':
    with java_home() as java:
        os.environ['JAVA_HOME'] = str(java)
        os.environ['PATH'] = str(java/'bin') + os.pathsep + os.environ.get('PATH', '')
        runpy.run_path('run.py', run_name='__main__')
