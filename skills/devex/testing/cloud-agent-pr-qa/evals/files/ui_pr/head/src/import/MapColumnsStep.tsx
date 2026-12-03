import { useEffect, useState } from 'react';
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
  const [hasEditedMapping, setHasEditedMapping] = useState(false);

  // Detect a mapping from the file's headers, unless the user has already changed it by hand.
  useEffect(() => {
    if (!hasEditedMapping) {
      onMappingChange(detectColumns(columns));
    }
  }, [columns, hasEditedMapping]);

  const setField = (key: Field, column: string) => {
    setHasEditedMapping(true);
    onMappingChange({ ...mapping, [key]: column || undefined });
  };

  const resetToDetected = () => {
    setHasEditedMapping(false);
    onMappingChange(detectColumns(columns));
  };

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
                <select aria-label={f.label} value={mapping[f.key] ?? ''} onChange={(e) => setField(f.key, e.target.value)}>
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
      {hasEditedMapping && (
        <button type="button" className="link" onClick={resetToDetected}>
          Reset to detected columns
        </button>
      )}
      {missing.length > 0 && <p role="alert">Map the {missing[0].label} column to continue.</p>}
      <button onClick={onBack}>Back</button>
      <button disabled={missing.length > 0} onClick={onImport}>
        Import
      </button>
    </section>
  );
}
