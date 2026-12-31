"""Run each of the prelude's test files on its own, so that a test that never finishes doesn't hide what's wrong with the others."""
import concurrent.futures, glob, os, re, signal, subprocess, sys

WINDOWS = os.name == "nt"
LIMIT = 300  # seconds for each file


def run(args):
    options = {} if WINDOWS else {"start_new_session": True}
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **options)
    try:
        return proc.communicate(timeout=LIMIT)[0].decode("utf-8", "replace").replace("\r\n", "\n"), False
    except subprocess.TimeoutExpired:
        if WINDOWS:
            subprocess.call(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
        return proc.communicate(timeout=60)[0].decode("utf-8", "replace").replace("\r\n", "\n"), True


def test(path):
    hung, outputs = [], []
    for _ in range(8):
        # (-X faulthandler, and where it is just before it's stopped)
        out, timed_out = run([
            sys.executable, "-u", "-c", "import sys; sys.path.pop(0); import pytest; sys.exit(pytest.main(sys.argv[1:]))", "-p", "no:xonsh", "-p", "no:cacheprovider", "-v", "--tb=short",
            "-o", "faulthandler_timeout=" + str(LIMIT - 60), path,
        ] + [arg for name in hung for arg in ("--deselect", name)])
        outputs.append(out)
        if not timed_out:
            break
        started = [line.split("::", 1) for line in out.splitlines() if "::" in line and re.match(r"\S+\.py::", line)]
        last = started[-1] if started else None
        if last is None or re.search(r" (PASSED|FAILED|SKIPPED|ERROR|XFAIL)", last[1]):
            hung.append(path + " (between tests)")
            break
        hung.append(path.replace(os.sep, "/") + "::" + re.split(r"\s+Timeout|\s*$", last[1])[0])
    return path, hung, outputs


paths = sorted(glob.glob(os.path.join("prelude", "tests", "**", "test_*.py"), recursive=True))
print(len(paths), "files", flush=True)
bad = []
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    for path, hung, outputs in pool.map(test, paths):
        failed = re.findall(r"^(?:FAILED|ERROR) .*", outputs[-1], re.M)
        crashed = not hung and not re.search(r"^=+ .*\d+ \w+.* in ", outputs[-1], re.M)
        if hung or failed or crashed:
            bad.append((path, hung, failed, crashed))
            print("\n######## " + path, flush=True)
            for name in hung:
                print("HUNG " + name)
            for out in outputs:
                print(out[-30000:])
            sys.stdout.flush()
print("\n\n@@@@@@@@ SUMMARY")
for path, hung, failed, crashed in bad:
    for name in hung:
        print("@@ HUNG " + name)
    for line in failed:
        print("@@ " + line[:300])
    if crashed:
        print("@@ CRASHED " + path)
print("@@", len(paths), "files,", len(bad), "with something wrong")
