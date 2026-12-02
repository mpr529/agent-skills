export interface Board {
  id: string;
  name: string;
  archived: boolean;
}

export interface BoardListResponse {
  data: Board[];
}
