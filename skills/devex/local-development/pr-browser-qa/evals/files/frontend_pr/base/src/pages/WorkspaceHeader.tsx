import { Breadcrumbs } from '../ui';
import { WorkspaceMenu } from '../features/workspace/WorkspaceMenu';
import type { Workspace } from '../types';

export function WorkspaceHeader({ workspace }: { workspace: Workspace }) {
  return (
    <header className="workspace-header">
      <Breadcrumbs items={[{ label: 'Workspaces', href: '/workspaces' }, { label: workspace.name }]} />
      <div className="workspace-header__actions">
        <WorkspaceMenu workspace={workspace} />
      </div>
    </header>
  );
}
