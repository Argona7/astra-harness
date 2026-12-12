![Astra Harness. The same test fails before the fix and passes afterward.](assets/hero.png)

# Astra Harness

**Send this repo link to Astra 6.3** with your bug and this request.

> Follow PLAYBOOK.md. Reproduce the bug, fix it and show the same test failing before and passing after.

Here's what the local demo prints for a checkout bug.

```text
Demo   Free shipping starts at $50. The store still charges $5.
Patch  total > 50  ->  total >= 50
RED    1 failed   test_shipping.py:6
GREEN  1 passed   test_shipping.py:6
```

## Use it with your agent

Give the agent access to the link, your project and its test runner. If it can't open links, attach [PLAYBOOK.md](PLAYBOOK.md) using GitHub's **Download raw file** button. The playbook needs no installation.

Agents, read [PLAYBOOK.md](PLAYBOOK.md) first and apply it to the user's bug.

## Try the demo

From a downloaded, reviewed copy, run one command with Python 3.9+ on macOS or Linux.

```sh
python3 -I harness.py demo
```

The demo applies a built-in patch to disposable copies. The receipt also prints SHA-256 hashes of the test and both source versions.

## Check your own fix

For small Python regressions, [harness.py](harness.py) checks one `unittest` method with one direct `self.assertEqual` call. From the project root, point to your reviewed copy of the script and list the test followed by every local source file it needs.

```sh
proof=$(python3 -I harness.py red test_shipping.py shipping.py)
# After RED, fix shipping.py. Keep the test unchanged.
python3 -I harness.py green "$proof" test_shipping.py shipping.py
```

Keep the same shell or save the token from standard output. Both steps exit zero on their expected result. Stop on a nonzero exit. A changed test, skipped assertion, unchanged source, crash or timeout blocks the receipt.

**Scope.** Use trusted, deterministic code only. Each run copies the listed relative `.py` files to a temporary directory and starts Python without inheriting your environment variables, standard library only and a 10-second timeout. Tests retain your system permissions. File names and hashes appear in the receipt. Review them before sharing. Tokens are unsigned and can be fabricated. Rerun the test and inspect the diff.

The agent writes the fix. This independent project makes no model calls and needs no API key. Your agent's usual costs and permissions apply.

Run the CLI tests with `python3 -I test_harness.py`.

Built by [@Argona0x](https://x.com/Argona0x).
