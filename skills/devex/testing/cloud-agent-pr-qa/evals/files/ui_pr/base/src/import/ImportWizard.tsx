import { useState } from 'react';
import { importObligations } from '../api/obligations';
import { MapColumnsStep, type ColumnMapping } from './MapColumnsStep';
import { UploadStep } from './UploadStep';

export function ImportWizard({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState<1 | 2>(1);
  const [file, setFile] = useState<File | null>(null);
  const [columns, setColumns] = useState<string[]>([]);
  const [mapping, setMapping] = useState<ColumnMapping>({});

  return (
    <div role="dialog" aria-label="Import obligations">
      <h2>Import obligations</h2>
      <p>Step {step} of 2</p>
      {step === 1 && (
        <UploadStep
          file={file}
          onFileParsed={(f, cols) => {
            setFile(f);
            setColumns(cols);
          }}
          onNext={() => setStep(2)}
        />
      )}
      {step === 2 && (
        <MapColumnsStep
          columns={columns}
          mapping={mapping}
          onMappingChange={setMapping}
          onBack={() => setStep(1)}
          onImport={async () => {
            await importObligations(file!, mapping);
            onDone();
          }}
        />
      )}
    </div>
  );
}
