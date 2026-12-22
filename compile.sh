#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p .cache/classes
javac -encoding UTF-8 -cp 'lib/*' -d .cache/classes src/*.java
