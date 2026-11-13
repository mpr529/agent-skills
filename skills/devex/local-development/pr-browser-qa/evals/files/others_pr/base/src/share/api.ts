import { apiClient } from '../lib/apiClient';

export async function shareWorkspace(workspaceId: string, email: string): Promise<Response> {
  return apiClient.post(`/api/v1/workspaces/${workspaceId}/shares`, { email, role: 'editor' });
}
