"""Synthetic test used by trackday's own tests.

It deliberately hard-codes the container path, the way many real tasks do.
Run it directly with ``python /tests/test_outputs.py``; it needs no test framework.
"""

import subprocess
import sys


def test_answer():
    result = subprocess.run(
        [sys.executable, "/workspace/answer.py"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


if __name__ == "__main__":
    test_answer()
    print("answer ok")
