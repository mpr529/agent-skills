import { useQuery, type UseQueryResult } from "@tanstack/react-query";

import type { Board, BoardListResponse } from "../board.js";
import { fetchBoards } from "../network/fetch-boards.js";
import { boardsQueryKeys } from "./boards-query-keys.js";

export function useBoardsQuery(): UseQueryResult<Board[], Error> {
  return useQuery<BoardListResponse, Error, Board[]>({
    queryFn: fetchBoards,
    queryKey: boardsQueryKeys.all,
    select: (response) => response.data,
  });
}
