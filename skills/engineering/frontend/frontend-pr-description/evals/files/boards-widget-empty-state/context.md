# Branch context

Repository: `acme/workspace-frontend` (pnpm monorepo, React + TypeScript)
The repository has no `.github/PULL_REQUEST_TEMPLATE.md`.
Branch: `FEF-1502-boards-widget-empty-state`
Base: `master`
PR #318 is already open for this branch. Its current body is:

```
wip
```

## Commits

```
e19a7f3 FEF-1502 boards widget empty and error states
0b2c4d5 FEF-1502 rename Boards heading to Dashboards
91aa3c2 FEF-1502 unit tests for boards widget states
```

## Ticket FEF-1502: Boards widget shows a blank card

When a workspace has no dashboards, the home page boards widget renders an empty
white card. When the dashboards request fails it spins forever.

Acceptance criteria:

- With no dashboards, the widget shows "No dashboards yet" and a **New dashboard** button.
- If dashboards fail to load, the widget shows "Couldn't load dashboards" and a **Try again** button that retries.
- The widget heading reads **Dashboards** (product renamed Boards to Dashboards).

## Relevant unchanged file (for reference)

`packages/home/src/HomePage.tsx` on `master`:

```tsx
import { useAbilities } from '@acme/abilities';
import { BoardsWidget } from './widgets/BoardsWidget';
import { ReportsWidget } from './widgets/ReportsWidget';
import { RecentFilesWidget } from './widgets/RecentFilesWidget';

export function HomePage() {
  const abilities = useAbilities();
  return (
    <main>
      <RecentFilesWidget />
      <BoardsWidget />
      {abilities.has('reports:view') && <ReportsWidget />}
    </main>
  );
}
```
