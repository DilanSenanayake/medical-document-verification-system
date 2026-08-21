import { useState, useCallback, DragEvent, ChangeEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMe, useLogout } from "../hooks/useAuth";
import { documentsApi, isAllowedDocument } from "../api/client";

function FileDropZone({
  label,
  hint,
  file,
  onFile,
  disabled,
}: {
  label: string;
  hint: string;
  file: File | null;
  onFile: (f: File | null) => void;
  disabled?: boolean;
}) {
  const [dragging, setDragging] = useState(false);

  const accept = (f: File | undefined) => {
    if (!f) return;
    if (!isAllowedDocument(f)) {
      return;
    }
    onFile(f);
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (disabled) return;
    accept(e.dataTransfer.files?.[0]);
  };

  const onChange = (e: ChangeEvent<HTMLInputElement>) => {
    accept(e.target.files?.[0]);
    e.target.value = "";
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      className={`relative border-2 border-dashed rounded-xl p-8 text-center transition-colors ${
        dragging
          ? "border-blue-500 bg-blue-50"
          : file
            ? "border-green-400 bg-green-50"
            : "border-slate-300 bg-white hover:border-blue-300"
      }`}
    >
      <p className="text-sm font-semibold text-slate-700 mb-1">{label}</p>
      <p className="text-xs text-slate-500 mb-4">{hint}</p>
      {file ? (
        <div className="space-y-2">
          <p className="text-sm text-green-700 font-medium truncate">{file.name}</p>
          <p className="text-xs text-slate-400">{(file.size / 1024).toFixed(1)} KB</p>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onFile(null)}
            className="text-xs text-red-500 hover:underline"
          >
            Remove
          </button>
        </div>
      ) : (
        <label className="cursor-pointer inline-block">
          <span className="text-sm text-blue-600 font-medium hover:underline">
            Choose file
          </span>
          <span className="text-sm text-slate-400"> or drag & drop</span>
          <input
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            className="hidden"
            disabled={disabled}
            onChange={onChange}
          />
        </label>
      )}
    </div>
  );
}

export default function UploadPage() {
  const { data: user } = useMe();
  const logout = useLogout();
  const navigate = useNavigate();

  const [primary, setPrimary] = useState<File | null>(null);
  const [reference, setReference] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const validate = useCallback((): string | null => {
    if (!primary) return "Select a primary document.";
    if (!reference) return "Select a reference document.";
    if (!isAllowedDocument(primary)) return "Primary must be PDF or DOCX.";
    if (!isAllowedDocument(reference)) return "Reference must be PDF or DOCX.";
    return null;
  }, [primary, reference]);

  async function handleSubmit() {
    const validationError = validate();
    if (validationError) {
      setError(validationError);
      return;
    }
    setError(null);
    // Optimistic UI — show processing before the round-trip completes
    setSubmitting(true);
    try {
      const { data } = await documentsApi.upload(primary!, reference!);
      navigate(`/jobs/${data.job_id}`);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        "Upload failed. Please try again.";
      setError(String(detail));
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <nav className="bg-white border-b border-slate-200 px-6 py-4 flex items-center justify-between">
        <Link to="/dashboard" className="text-xl font-bold text-blue-700">
          MedVerify
        </Link>
        <div className="flex items-center gap-4">
          <span className="text-sm text-slate-600">{user?.email}</span>
          <button
            onClick={logout}
            className="text-sm text-red-500 hover:text-red-700 font-medium"
          >
            Sign out
          </button>
        </div>
      </nav>

      <main className="max-w-3xl mx-auto py-10 px-6">
        <h1 className="text-2xl font-semibold text-slate-800 mb-2">Upload documents</h1>
        <p className="text-sm text-slate-500 mb-8">
          Upload a primary clinical document and select a reference formulary (PDF or DOCX).
          For this demo, upload the provided reference each run; the backend caches embeddings by
          content hash so re-uploads of the same file skip re-embedding.
        </p>

        <div className="grid gap-4 sm:grid-cols-2 mb-6">
          <FileDropZone
            label="Primary document"
            hint="Prescription / clinical note"
            file={primary}
            onFile={setPrimary}
            disabled={submitting}
          />
          <FileDropZone
            label="Reference document"
            hint="Drug monograph / guidelines"
            file={reference}
            onFile={setReference}
            disabled={submitting}
          />
        </div>

        {error && (
          <p className="mb-4 text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
            {error}
          </p>
        )}

        <button
          type="button"
          onClick={handleSubmit}
          disabled={submitting || !primary || !reference}
          className="w-full sm:w-auto px-8 py-2.5 bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-semibold rounded-lg text-sm transition-colors"
        >
          {submitting ? "Processing…" : "Start verification"}
        </button>
      </main>
    </div>
  );
}
