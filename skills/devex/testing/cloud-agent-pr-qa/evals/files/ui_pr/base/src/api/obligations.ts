export async function importObligations(file: File, mapping: Record<string, string | undefined>) {
  const body = new FormData();
  body.append('file', file);
  body.append('mapping', JSON.stringify(mapping));
  const res = await fetch('/api/obligations/import', { method: 'POST', body });
  if (!res.ok) throw new Error(`Import failed: ${res.status}`);
}
