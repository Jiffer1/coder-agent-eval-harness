#!/bin/bash
set -Eeuo pipefail

cd /workspace

set +e
python /tests/test_outputs.py
exit_code=$?
set -e

if [ $exit_code -eq 0 ]; then
    echo 1 > /logs/verifier/reward.txt
else
    echo 0 > /logs/verifier/reward.txt
fi

exit 0
