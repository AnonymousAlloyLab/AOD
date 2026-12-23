"""Start a source checkout or the precompiled AOD distribution."""
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
RUNTIME = 'lib/aod-evaluator.jar'


def compile_java(destination):
    compiler = shutil.which('javac')
    if not compiler:
        raise ValueError('Building from source requires a JDK 17+ with javac on PATH.')
    destination.mkdir(parents=True, exist_ok=True)
    sources = sorted(p.relative_to(ROOT) for p in (ROOT/'src').glob('*.java'))
    result = subprocess.run([compiler, '--release', '17', '-encoding', 'UTF-8', '-cp', 'lib/*',
                             '-d', destination, *sources], cwd=ROOT)
    if result.returncode:
        raise ValueError('Java compilation failed. Check javac -version and the messages above.')


def prepare():
    java = shutil.which('java')
    if not java:
        raise ValueError('Install Java 17+ and put java on PATH.')
    probe = subprocess.run([java, '-XshowSettings:properties', '-version'],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    version = re.search(rb'java\.specification\.version\s*=\s*(\d+)', probe.stdout)
    if probe.returncode or not version or int(version[1]) < 17:
        raise ValueError('AOD needs Java 17 or newer. Check java -version.')
    if (ROOT/'src').is_dir():
        if (ROOT/RUNTIME).exists():
            raise ValueError('Extract the AOD distribution separately from the source checkout.')
        compile_java(ROOT/'.cache/classes')
    elif not (ROOT/RUNTIME).is_file():
        raise ValueError('Missing the packaged evaluator. Extract the entire AOD archive.')


if __name__ == '__main__':
    minimum = (3, 13) if sys.platform == 'win32' else (3, 10)
    if sys.version_info < minimum:
        sys.exit('AOD needs Python %d.%d or newer on this platform.' % minimum)
    if sys.argv[1:] == ['--compile-only']:
        try:
            prepare()
        except ValueError as exc:
            sys.exit(str(exc))
    else:
        from server import main
        main(prepare)
