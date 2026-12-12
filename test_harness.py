"""Black-box tests. All project files live in disposable directories."""

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("harness.py").resolve()
TEST = """import unittest
from cart import due

class Checkout(unittest.TestCase):
    def test_exact_threshold(self):
        self.assertEqual(due(50), 50)
"""
BUG = "def due(total): return total if total > 50 else total + 5\n"
FIX = BUG.replace(">", ">=")


class Harness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.test = self.root / "test_cart.py"
        self.source = self.root / "cart.py"
        self.test.write_text(TEST)
        self.source.write_text(BUG)

    def cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-I", str(CLI), *args], cwd=self.root,
            text=True, capture_output=True, timeout=20,
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("GREEN", result.stdout)
            self.assertNotIn("Traceback", result.stderr)
        return result.stdout + result.stderr

    def red(self):
        out = self.cli("red", self.test.name, self.source.name)
        self.assertIn("RED", out)
        return out.splitlines()[0]

    def green(self, token, ok=True):
        return self.cli("green", token, self.test.name, self.source.name, ok=ok)

    def test_receipt_binds_the_test_and_both_versions(self):
        token = self.red()
        self.source.write_text(FIX)
        receipt = self.green(token)
        self.assertIn("GREEN", receipt)
        self.assertIn("test_cart.py", receipt)
        self.assertIn("cart.py", receipt)
        for data in (TEST, BUG, FIX):
            self.assertIn(hashlib.sha256(data.encode()).hexdigest(), receipt)
        self.assertEqual(set(self.root.iterdir()), {self.test, self.source})

    def test_skipping_the_bug_after_the_change_is_not_a_fix(self):
        self.test.write_text(TEST.replace("        self.",
            "        if due(50) == 50: self.skipTest('skip')\n        self."))
        token = self.red()
        self.source.write_text(FIX)
        self.green(token, ok=False)

    def test_the_failed_assertion_must_run_again(self):
        self.test.write_text(TEST.replace("        self.",
            "        if due(50) == 50: return\n        self."))
        token = self.red()
        self.source.write_text(FIX)
        self.green(token, ok=False)

    def test_rejects_non_project_files_before_running(self):
        link = self.root / "link.py"
        link.symlink_to(self.source)
        for name in (str(self.test), "../outside.py", "link.py", ".env",
                     "a;echo.py", "missing.py", self.source.name):
            with self.subTest(name=name):
                self.cli("red", name, self.source.name, ok=False)

    def test_demo_is_repeatable_and_leaves_the_project_untouched(self):
        snapshot = {p.name: p.read_bytes() for p in self.root.iterdir()}
        demo = self.cli("demo")
        self.assertIn("RED", demo)
        self.assertIn("GREEN", demo)
        self.assertIn("test_shipping.py", demo)
        self.assertEqual(demo, self.cli("demo"))
        self.assertEqual(snapshot, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_invalid_args_do_not_echo_secrets(self):
        self.assertNotIn("SENSITIVE", self.cli("--SENSITIVE", ok=False))

    def test_invalid_subcommand_does_not_echo_secrets(self):
        self.assertNotIn("SENSITIVE", self.cli("SENSITIVE", ok=False))

    def test_a_broken_fixture_is_not_a_reproduction(self):
        self.test.write_text(TEST.replace("test_exact_threshold", "setUp")
                             + "    def test_checkout(self): pass\n")
        self.cli("red", self.test.name, self.source.name, ok=False)

    def test_red_stdout_is_one_reusable_token(self):
        result = subprocess.run(
            [sys.executable, "-I", str(CLI), "red", self.test.name, self.source.name],
            cwd=self.root, check=True, capture_output=True, text=True,
        )
        self.assertIn("RED", result.stderr)
        self.assertEqual(len(result.stdout.split()), 1)
        self.source.write_text(FIX)
        self.green(result.stdout.strip())

    def test_an_error_is_not_a_failed_assertion(self):
        for code in ("import missing_dependency", "syntax error", "raise AssertionError()",
                     "import sys; sys.exit(0)", "import sys; sys.exit(1)", "",
                     TEST.replace(
                         "self.assertEqual(due(50), 50)", "raise RuntimeError('SENSITIVE')")):
            with self.subTest(code=code):
                self.test.write_text(code)
                out = self.cli("red", self.test.name, self.source.name, ok=False)
                self.assertNotIn("SENSITIVE", out)
                self.assertNotIn("RED", out)

    def test_the_test_must_first_fail(self):
        self.source.write_text(FIX)
        out = self.cli("red", self.test.name, self.source.name, ok=False)
        self.assertIn("Already passing", out)

    def test_a_green_receipt_requires_a_passing_fix(self):
        token = self.red()
        self.assertIn("No source changed", self.green(token, ok=False))
        self.source.write_text(BUG + "\n")
        self.assertIn("Still failing", self.green(token, ok=False))
        self.source.write_text("raise RuntimeError('SENSITIVE')")
        self.assertNotIn("SENSITIVE", self.green(token, ok=False))

    def test_an_edited_test_or_invalid_token_cannot_turn_green(self):
        token = self.red()
        self.source.write_text(FIX)
        self.green("", ok=False)
        self.green(token + "1", ok=False)
        self.test.write_text(TEST + "# edit\n")
        self.assertIn("Token mismatch", self.green(token, ok=False))

    def test_a_different_assertion_cannot_turn_green(self):
        self.test.write_text(TEST.replace(
            "        self.", "        if due(50) == 50:\n"
            "            self.assertEqual(0, 0)\n            return\n        self."))
        token = self.red()
        self.source.write_text(FIX)
        self.assertIn("Different test or assertion", self.green(token, ok=False))

    def test_child_output_and_file_edits_stay_in_the_copy(self):
        self.test.write_text(
            "import sys\nfrom pathlib import Path\n"
            "print('SENSITIVE')\nprint('SENSITIVE', file=sys.stderr)\n"
            "Path('cart.py').write_text('def due(total): return 0')\n"
            "Path('extra').touch()\n" + TEST
        )
        out = self.cli("red", self.test.name, self.source.name)
        self.assertIn("RED", out)
        self.assertNotIn("SENSITIVE", out)
        self.assertEqual(self.source.read_text(), BUG)
        self.assertFalse((self.root / "extra").exists())

    def test_only_listed_dependencies_are_copied(self):
        folder = self.root / "shop"
        folder.mkdir()
        module = folder / "pricing.py"
        module.write_text(BUG)
        self.source.write_text("from shop.pricing import due\n")
        args = [self.test.name, self.source.name, "shop/pricing.py"]
        self.cli("red", *args[:2], ok=False)
        token = self.cli("red", *args).splitlines()[0]
        module.write_text(FIX)
        receipt = self.cli("green", token, *args)
        self.assertIn("shop/pricing.py", receipt)


if __name__ == "__main__":
    unittest.main()
