"""Earshot - build the firmware's sound arithmetic for this computer and run it on made-up sound.

    python3 firmware/host_test/run_host_test.py

Needs a C++ compiler (clang++ or g++). Writes out/host_test_report.json, prints every check,
and exits 1 when one fails. This tests EarshotCore.h, the file the sketch compiles too. It does
not test a microphone, a board or a shell.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"


def main():
    compiler = shutil.which("clang++") or shutil.which("g++")
    if not compiler:
        print("no C++ compiler found (clang++ or g++)")
        return 2
    OUT.mkdir(exist_ok=True)
    binary = OUT / "core_host"
    build = subprocess.run(
        [compiler, "-std=c++11", "-O2", "-Wall", "-Wextra", "-o", str(binary), str(HERE / "core_host.cpp")],
        capture_output=True,
        text=True,
    )
    if build.returncode != 0:
        print(build.stderr)
        return 2
    warnings = [line for line in build.stderr.splitlines() if "warning" in line]

    run = subprocess.run([str(binary)], capture_output=True, text=True)
    report = json.loads(run.stdout)
    report["compiler"] = subprocess.run([compiler, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    report["compiler_warnings"] = len(warnings)
    (OUT / "host_test_report.json").write_text(json.dumps(report, indent=2) + "\n")
    binary.unlink()

    for check in report["checks"]:
        mark = "ok  " if check["pass"] else "FAIL"
        print(f"{mark} {check['name']}: {check['got']:.5g} (wanted {check['wanted']})")
    print(f"{report['passed']} passed, {report['failed']} failed, {len(warnings)} compiler warnings")
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
