#!/bin/bash
set -Eeuo pipefail
cd /workspace
set +e
python -c "import main; assert main.add_one(1) == 2"
exit_code=$?
set -e
mkdir -p /logs/verifier
if [ $exit_code -eq 0 ]; then
    echo 1 > /logs/verifier/reward.txt
else
    echo 0 > /logs/verifier/reward.txt
fi
exit 0
