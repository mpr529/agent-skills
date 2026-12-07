import { getSession } from "@scope/session";
import { getServiceUrl } from "@workiva/environment";

import type { BoardListResponse } from "../board.js";

export async function fetchBoards(): Promise<BoardListResponse> {
  const { accessToken } = await getSession();
  const response = await fetch(`${getServiceUrl("config-ui")}/api/v1/boards`, {
    headers: { authorization: `Bearer ${accessToken}` },
  });
  if (!response.ok) {
    throw new Error(`Fetching boards failed (status: ${response.status})`);
  }
  return (await response.json()) as BoardListResponse;
}
