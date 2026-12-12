"""Record a failing regression and check the same test after a fix."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run_test(files):
    with tempfile.TemporaryDirectory() as tmp:
        for name, content in files.items():
            target = Path(tmp, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", RUNNER, next(iter(files))],
            cwd=tmp, env={}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=10,
        )
        require(result.returncode == 0, "Test process failed. Check it locally.")
        match = re.fullmatch(rb"(failed|passed) ([a-f0-9]{64}) ([0-9]+)", result.stdout)
        require(match, "Need one unittest with one self.assertEqual. Check skips and errors.")
        return tuple(part.decode() for part in match.groups())


# Fixed child program. Only a reviewed test path is passed as data.
RUNNER = """
import hashlib, os, runpy, sys, types, unittest

report = os.dup(1)
os.dup2(2, 1)
sys.path.insert(0, os.getcwd())
calls = []
original = unittest.TestCase.assertEqual

def record(case, *args, **kwargs):
    caller = sys._getframe(1)
    if (caller.f_code.co_filename == sys.argv[1]
            and caller.f_code.co_name == case.id().split(".")[-1]):
        calls.append([case.id(), caller.f_lineno, "started"])
        try:
            original(case, *args, **kwargs)
        except AssertionError:
            calls[-1][2] = "failed"
            raise
        calls[-1][2] = "passed"
    else:
        original(case, *args, **kwargs)

unittest.TestCase.assertEqual = record
module = types.ModuleType("regression")
module.__dict__.update(runpy.run_path(sys.argv[1]))
suite = unittest.defaultTestLoader.loadTestsFromModule(module)
result = unittest.TestResult()
suite.run(result)
if (result.testsRun == 1 and len(calls) == 1 and not result.errors
        and not result.skipped and not result.expectedFailures
        and not result.unexpectedSuccesses):
    case, line, outcome = calls[0]
    if (outcome == "failed" and len(result.failures) == 1) or (
            outcome == "passed" and result.wasSuccessful()):
        fingerprint = hashlib.sha256(case.encode()).hexdigest()
        os.write(report, f"{outcome} {fingerprint} {line}".encode())
"""


def snapshot(names):
    require(len(names) == len({name.lower() for name in names}), "Duplicate input.")
    files = {}
    for name in names:
        path = Path(name)
        require(re.fullmatch(r"([A-Za-z0-9_][A-Za-z0-9_-]*/)*[A-Za-z0-9_][A-Za-z0-9_-]*\.py", name),
                "Use simple, relative .py paths.")
        require(path.is_file() and path.resolve() == Path.cwd() / path,
                "Expected a regular file without symlinks.")
        files[name] = path.read_bytes()
    return files


def check(files, token=None):
    test, *sources = files
    test_hash = digest(files[test])
    hashes = [digest(files[name]) for name in sources]
    binding = [str(Path.cwd()), test, test_hash, sources, sys.version]

    def stamp(before, case, line):
        return digest(json.dumps([binding, before, case, line]).encode())

    if token is None:
        outcome, case, line = run_test(files)
        require(outcome == "failed", "Already passing. Reproduce the bug first.")
        return ".".join([stamp(hashes, case, line), case, line, *hashes])

    parts = token.split(".")
    require(len(parts) == len(sources) + 3, "Invalid token.")
    signature, case, line, *before = parts
    require(all(re.fullmatch("[0-9a-f]{64}", h) for h in [case, *before])
            and re.fullmatch("[0-9]+", line) and signature == stamp(before, case, line),
            "Token mismatch. Check the test, files and workspace.")
    require(before != hashes, "No source changed.")
    outcome, new_case, new_line = run_test(files)
    require((case, line) == (new_case, new_line), "Different test or assertion.")
    require(outcome == "passed", "Still failing.")
    print(f"RED    1 failed   {test}:{line}")
    print(f"GREEN  1 passed   {test}:{line}")
    print(f"Test   {test_hash}  {test}")
    for name, old, new in zip(sources, before, hashes):
        print(f"Before {old}  {name}")
        print(f"After  {new}  {name}")


def demo():
    files = {
        "test_shipping.py": b"""import unittest
from shipping import fee

class Shipping(unittest.TestCase):
    def test_free_at_50(self):
        self.assertEqual(fee(50), 0)
""",
        "shipping.py": b"def fee(total): return 0 if total > 50 else 5\n",
    }
    print("Demo   Free shipping starts at $50. The store still charges $5.")
    token = check(files)
    files["shipping.py"] = files["shipping.py"].replace(b">", b">=")
    print("Patch  total > 50  ->  total >= 50")
    check(files, token)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. See --help.\n")


def main():
    parser = Parser(prog="harness.py", description=__doc__)
    commands = parser.add_subparsers(dest="phase", required=True)
    commands.add_parser("demo", help="Run the built-in shipping regression.")
    for phase in ("red", "green"):
        cmd = commands.add_parser(phase)
        if phase == "green":
            cmd.add_argument("token")
        cmd.add_argument("test")
        cmd.add_argument("sources", nargs="+")
    args = parser.parse_args()
    try:
        if args.phase == "demo":
            return demo()
        files = snapshot([args.test, *args.sources])
        token = check(files, getattr(args, "token", None))
        if token:
            print(f"RED    1 failed   {args.test}:{token.split('.')[2]}", file=sys.stderr)
            print(token)
    except subprocess.TimeoutExpired:
        sys.exit("Blocked. Test exceeded 10 seconds.")
    except OSError:
        sys.exit("Blocked. Could not read the inputs or launch Python.")
    except ValueError as error:
        sys.exit(f"Blocked. {error}")


if __name__ == "__main__":
    main()
