export type Field = 'name' | 'dueDate' | 'owner' | 'frequency';

export const FIELDS: { key: Field; label: string; required: boolean }[] = [
  { key: 'name', label: 'Name', required: true },
  { key: 'dueDate', label: 'Due date', required: true },
  { key: 'owner', label: 'Owner', required: false },
  { key: 'frequency', label: 'Frequency', required: false },
];

const SYNONYMS: Record<Field, string[]> = {
  name: ['name', 'obligation', 'title'],
  dueDate: ['due date', 'due', 'deadline'],
  owner: ['owner', 'assignee'],
  frequency: ['frequency', 'recurrence'],
};

export function detectColumns(columns: string[]): Partial<Record<Field, string>> {
  const mapping: Partial<Record<Field, string>> = {};
  for (const f of FIELDS) {
    const match = columns.find((c) => SYNONYMS[f.key].includes(c.trim().toLowerCase()));
    if (match) mapping[f.key] = match;
  }
  return mapping;
}
