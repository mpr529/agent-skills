import { useEffect } from 'react';
import { detectColumns, FIELDS, type Field } from './detectColumns';

export type ColumnMapping = Partial<Record<Field, string>>;

type Props = {
  columns: string[];
  mapping: ColumnMapping;
  onMappingChange: (mapping: ColumnMapping) => void;
  onBack: () => void;
  onImport: () => void;
};

export function MapColumnsStep({ columns, mapping, onMappingChange, onBack, onImport }: Props) {
  // Detect a mapping from the file's headers every time this step opens.
  useEffect(() => {
    onMappingChange(detectColumns(columns));
  }, [columns]);

  const missing = FIELDS.filter((f) => f.required && !mapping[f.key]);

  return (
    <section aria-label="Map columns">
      <table>
        <thead>
          <tr>
            <th>Field</th>
            <th>Column in your file</th>
          </tr>
        </thead>
        <tbody>
          {FIELDS.map((f) => (
            <tr key={f.key}>
              <td>
                {f.label}
                {f.required && ' *'}
              </td>
              <td>
                <select
                  aria-label={f.label}
                  value={mapping[f.key] ?? ''}
                  onChange={(e) => onMappingChange({ ...mapping, [f.key]: e.target.value || undefined })}
                >
                  <option value="">Don't import</option>
                  {columns.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button onClick={onBack}>Back</button>
      <button disabled={missing.length > 0} onClick={onImport}>
        Import
      </button>
    </section>
  );
}
