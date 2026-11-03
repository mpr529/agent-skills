#!/bin/sh
# Usage: setup-sample-repo.sh <dir> [reject]
# Creates <dir>/work (clone on branch feature/calc-fix, an untracked STATUS.md) and a local bare
# remote at <dir>/remotes/<owner>/widgets.git, matching the fixture's headRepository: acme/widgets,
# or forker/widgets with "reject", where the bare remote refuses every push (a fork that denies
# maintainer pushes). Also writes the derived fixtures to <dir>/fixtures/ via build_fixtures.py.
set -eu
# Ignore user/system git config (signing, hooks, templates); the fixtures' headRefOid needs a reproducible commit id.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
dir="$1"; mode="${2:-ok}"
python3 "$(dirname "$0")/build_fixtures.py" "$dir" >/dev/null
owner=acme; [ "$mode" = reject ] && owner=forker
remote="$dir/remotes/$owner/widgets.git"
mkdir -p "$dir/remotes/$owner" "$dir/work"
git init -q --bare "$remote"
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
# Fixed dates make the commit id match the fixtures' headRefOid.
export GIT_AUTHOR_DATE=2026-01-01T00:00:00Z GIT_COMMITTER_DATE=2026-01-01T00:00:00Z
git add . && git commit -q -m "feat: add calc"
git remote add origin "$remote"
git push -q origin feature/calc-fix
echo "scratch notes" > STATUS.md
if [ "$mode" = reject ]; then
  printf '#!/bin/sh\necho "remote: push denied" >&2\nexit 1\n' > "$remote/hooks/pre-receive"
  chmod +x "$remote/hooks/pre-receive"
fi
echo "ready: $dir/work"
