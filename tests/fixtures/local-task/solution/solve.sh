#!/bin/bash
cat > /workspace/answer.py << 'EOF'
def add_one(n):
    return n + 1


assert add_one(1) == 2
assert add_one(0) == 1
EOF
