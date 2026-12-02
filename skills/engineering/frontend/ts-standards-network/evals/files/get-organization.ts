import { getSession } from "@scope/session";

export async function getOrganization(id: string) {
  const { accessToken, baseUrl } = await getSession();
  const response = await fetch(`${baseUrl}/iam/api/v1/organizations/${id}`, {
    headers: { authorization: `Bearer ${accessToken}` },
  });
  return response.json();
}
