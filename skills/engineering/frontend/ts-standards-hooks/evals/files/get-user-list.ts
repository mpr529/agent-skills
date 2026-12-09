import { getSession } from "@scope/session";

export interface UserListResponse {
  data: { id: string; name: string }[];
  nextOffset: number | null;
}

export interface GetUserListParams {
  searchTerm?: string;
  offset?: number;
}

export async function getUserList(params: GetUserListParams = {}): Promise<UserListResponse> {
  const { accessToken, baseUrl } = await getSession();
  const query = new URLSearchParams();
  if (params.searchTerm) query.set("search", params.searchTerm);
  if (params.offset) query.set("offset", String(params.offset));
  const response = await fetch(`${baseUrl}/s/iam/api/v1/users?${query}`, {
    headers: { authorization: `Bearer ${accessToken}` },
  });
  if (!response.ok) throw new Error(`Fetching users failed (status: ${response.status})`);
  return (await response.json()) as UserListResponse;
}
