#!/usr/bin/env sh
# No Android SDK is required for these transport-policy tests.
set -eu
cd "$(dirname "$0")/.."
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT HUP INT TERM
if command -v javac >/dev/null 2>&1; then
    javac --release 17 -d "$out" app/src/main/java/org/slowbooks/mobile/Connection.java tests/ConnectionTest.java
else
    # Some stripped Java runtimes include the compiler module but not javac
    # or ct.sym. This still checks Java 17 language/bytecode compatibility.
    java -m jdk.compiler/com.sun.tools.javac.Main -source 17 -target 17 -d "$out" app/src/main/java/org/slowbooks/mobile/Connection.java tests/ConnectionTest.java
fi
java -ea -cp "$out" org.slowbooks.mobile.ConnectionTest
