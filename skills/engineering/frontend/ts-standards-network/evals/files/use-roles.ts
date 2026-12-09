import { useQuery } from "@tanstack/react-query";
import { getSession } from "@scope/session";

export function useRoles(workspaceId: string) {
  return useQuery({
    queryKey: ["roles", workspaceId],
    queryFn: async () => {
      const { accessToken, baseUrl } = await getSession();
      const res = await fetch(baseUrl + "/s/iam/api/v1/workspaces/" + workspaceId + "/roles", {
        headers: { authorization: `Bearer ${accessToken}` },
      });
      return (await res.json()).data;
    },
  });
}
