type Props = {
  file: File | null;
  onFileParsed: (file: File, columns: string[]) => void;
  onNext: () => void;
};

export function UploadStep({ file, onFileParsed, onNext }: Props) {
  return (
    <section aria-label="Upload file">
      <label>
        CSV file
        <input
          type="file"
          accept=".csv"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            const header = (await f.text()).split('\n')[0];
            onFileParsed(f, header.split(',').map((c) => c.trim()));
          }}
        />
      </label>
      {file && <p>{file.name}</p>}
      <button disabled={!file} onClick={onNext}>
        Next
      </button>
    </section>
  );
}
