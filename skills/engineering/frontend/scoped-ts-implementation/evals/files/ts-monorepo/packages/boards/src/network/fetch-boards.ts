import { getSession } from "@scope/session";

import type { BoardListResponse } from "../board.js";

export async function fetchBoards(): Promise<BoardListResponse> {
  const { accessToken, baseUrl } = await getSession();
  const response = await fetch(`${baseUrl}/api/v1/boards`, {
    headers: { authorization: `Bearer ${accessToken}` },
  });
  if (!response.ok) {
    throw new Error(`Fetching boards failed (status: ${response.status})`);
  }
  return (await response.json()) as BoardListResponse;
}
