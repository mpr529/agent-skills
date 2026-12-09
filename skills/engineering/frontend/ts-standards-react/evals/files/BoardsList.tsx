import { useEffect, useMemo, useState } from "react";
import { fetchBoards } from "../network/fetch-boards";

export function BoardsList() {
  const [boards, setBoards] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    fetchBoards().then((r) => setBoards(r.data));
  }, []);
  const sorted = useMemo(() => [...boards].sort((a, b) => a.name.localeCompare(b.name)), [boards]);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <h2>Your boards</h2>
      {sorted.map((b) => (
        <button key={b.id} onClick={() => (window.location.href = `/boards/${b.id}`)}>
          {b.name}
        </button>
      ))}
    </div>
  );
}
