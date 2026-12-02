import { FormattedMessage } from "@workiva/intl";
import { Link, Stack } from "@workiva/unify";

import { useBoardsQuery } from "../hooks/use-boards-query.js";

export interface BoardsListProps {
  onBoardClick: (boardId: string) => void;
}

export function BoardsList({ onBoardClick }: BoardsListProps) {
  const { data, isPending, isError } = useBoardsQuery();
  if (isPending || isError) return null;
  return (
    <Stack spacing={1}>
      {data.map((board) => (
        <Link component="button" key={board.id} onClick={() => onBoardClick(board.id)}>
          {board.name}
        </Link>
      ))}
      <FormattedMessage id="boards.title" defaultMessage="Boards" />
    </Stack>
  );
}
