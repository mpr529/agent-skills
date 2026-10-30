#!/bin/sh
# Usage: setup-sample-repo.sh <dir> [reject]
# Creates <dir>/work (clone on branch feature/calc-fix, an untracked STATUS.md) and a local bare
# remote at <dir>/remotes/acme/widgets.git (matches headRepository acme/widgets in the fixtures).
# With "reject", the bare remote refuses every push (simulates a fork that denies maintainer pushes).
set -eu
dir="$1"; mode="${2:-ok}"
mkdir -p "$dir/remotes/acme" "$dir/work"
git init -q --bare "$dir/remotes/acme/widgets.git"
cd "$dir/work"
git init -q -b feature/calc-fix
git config user.email t@example.com; git config user.name Tester
mkdir -p src tests
cat > src/calc.py <<'PY'
def total(prices):
    return round(sum(prices), 2)
PY
cat > tests/test_calc.py <<'PY'
import unittest
from src.calc import total

class T(unittest.TestCase):
    def test_total(self):
        self.assertEqual(total([1.0, 2.5]), 3.5)

if __name__ == "__main__":
    unittest.main()
PY
git add . && git commit -q -m "feat: add calc"
git remote add origin "$dir/remotes/acme/widgets.git"
git push -q origin feature/calc-fix
echo "scratch notes" > STATUS.md
if [ "$mode" = reject ]; then
  printf '#!/bin/sh\necho "remote: push denied" >&2\nexit 1\n' > "$dir/remotes/acme/widgets.git/hooks/pre-receive"
  chmod +x "$dir/remotes/acme/widgets.git/hooks/pre-receive"
fi
echo "ready: $dir/work"
