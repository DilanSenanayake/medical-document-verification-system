import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMe, useLogout } from "../hooks/useAuth";
import { EntityBrief, JobResponse, jobsApi } from "../api/client";

function flagBadge(status: string): string {
  switch (status) {
    case "supported":
      return "bg-green-100 text-green-800 border-green-200";
    case "contradicted":
      return "bg-red-100 text-red-800 border-red-200";
    case "unsupported":
      return "bg-amber-100 text-amber-900 border-amber-200";
    default:
      return "bg-slate-100 text-slate-600 border-slate-200";
  }
}

export default function DocumentReviewPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const { data: user } = useMe();
  const logout = useLogout();

  const [job, setJob] = useState<JobResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    setLoading(true);
    jobsApi
      .get(jobId)
      .then((res) => {
        if (cancelled) return;
        setJob(res.data);
        const firstFlag = res.data.entities.find(
          (e) =>
            e.verification &&
            (e.verification.status === "contradicted" ||
              e.verification.status === "unsupported")
        );
        setSelectedId(firstFlag?.id ?? res.data.entities[0]?.id ?? null);
      })
      .catch(() => {
        if (!cancelled) setError("Failed to load document review.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [jobId]);

  const selected: EntityBrief | null = useMemo(() => {
    if (!job || !selectedId) return null;
    return job.entities.find((e) => e.id === selectedId) ?? null;
  }, [job, selectedId]);

  const flagged = useMemo(
    () =>
      (job?.entities ?? []).filter(
        (e) =>
          e.verification &&
          (e.verification.status === "contradicted" ||
            e.verification.status === "unsupported")
      ),
    [job]
  );

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      <nav className="bg-white border-b border-slate-200 px-6 py-4 flex items-center justify-between shrink-0">
        <Link to="/dashboard" className="text-xl font-bold text-blue-700">
          MedVerify
        </Link>
        <div className="flex items-center gap-4">
          <Link to={`/jobs/${jobId}`} className="text-sm text-blue-600 hover:underline">
            Pipeline
          </Link>
          <Link to="/upload" className="text-sm text-blue-600 hover:underline">
            New upload
          </Link>
          <span className="text-sm text-slate-600">{user?.email}</span>
          <button onClick={logout} className="text-sm text-red-500 hover:text-red-700 font-medium">
            Sign out
          </button>
        </div>
      </nav>

      {loading && (
        <div className="flex-1 flex items-center justify-center text-slate-500 text-sm gap-3">
          <span className="h-5 w-5 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
          Loading review…
        </div>
      )}

      {error && !job && (
        <div className="flex-1 flex items-center justify-center">
          <p className="text-red-600 text-sm">{error}</p>
        </div>
      )}

      {job && (
        <div className="flex-1 grid lg:grid-cols-2 min-h-0">
          {/* Primary document pane — extracted text (DOCX/PDF tradeoff) */}
          <section className="border-r border-slate-200 bg-white overflow-y-auto min-h-[50vh] lg:min-h-0">
            <div className="sticky top-0 bg-white/95 backdrop-blur border-b border-slate-100 px-6 py-3 z-10">
              <h1 className="text-sm font-semibold text-slate-800">Primary document</h1>
              <p className="text-xs text-slate-500 truncate">
                {job.primary_document?.filename ?? "—"}
              </p>
            </div>
            <div className="px-6 py-5">
              {job.primary_text ? (
                <pre className="whitespace-pre-wrap font-sans text-sm text-slate-700 leading-relaxed">
                  {job.primary_text}
                </pre>
              ) : (
                <p className="text-sm text-slate-500">
                  Extracted text is not available yet. Open the pipeline page and wait until the{" "}
                  <em>parsed</em> stage completes, then refresh.
                </p>
              )}
              <p className="mt-6 text-[11px] text-slate-400 border-t border-slate-100 pt-3">
                Rendering note: DOCX/PDF are shown as extracted plain text (not PDF.js). This avoids
                a DOCX→PDF conversion step and keeps provenance page markers visible.
              </p>
            </div>
          </section>

          {/* Analysis pane */}
          <section className="overflow-y-auto min-h-[50vh] lg:min-h-0 bg-slate-50">
            <div className="px-6 py-5 space-y-5">
              <div>
                <h2 className="text-lg font-semibold text-slate-800">Review</h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Summary, critical points, and flagged medication issues with citations.
                </p>
              </div>

              {job.summary && (
                <div className="bg-white border border-slate-200 rounded-xl p-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                    Summary
                  </h3>
                  <p className="text-sm text-slate-700 whitespace-pre-wrap leading-relaxed">
                    {job.summary.summary_text}
                  </p>
                </div>
              )}

              {job.critical_points.length > 0 && (
                <div className="bg-white border border-slate-200 rounded-xl p-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                    Critical points
                  </h3>
                  <ul className="space-y-2">
                    {job.critical_points.map((p) => (
                      <li key={p.id} className="text-sm">
                        <p className="text-slate-800">{p.text}</p>
                        <p className="text-xs text-slate-400 italic mt-0.5">“{p.source_excerpt}”</p>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-3">
                  Flagged issues ({flagged.length})
                </h3>
                {flagged.length === 0 ? (
                  <p className="text-sm text-slate-500">
                    No contradicted or unsupported medications.{" "}
                    {job.entities.length > 0
                      ? "All extracted medications were supported or not yet verified."
                      : "No entities extracted."}
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {flagged.map((e) => (
                      <li key={e.id}>
                        <button
                          type="button"
                          onClick={() => setSelectedId(e.id)}
                          className={`w-full text-left rounded-lg border px-3 py-2 transition-colors ${
                            selectedId === e.id
                              ? "border-blue-400 bg-blue-50"
                              : "border-slate-200 hover:border-slate-300 bg-white"
                          }`}
                        >
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-sm font-medium text-slate-800">{e.drug_name}</span>
                            <span
                              className={`text-[10px] uppercase font-semibold px-2 py-0.5 rounded-full border ${flagBadge(
                                e.verification!.status
                              )}`}
                            >
                              {e.verification!.status}
                            </span>
                          </div>
                          <p className="text-xs text-slate-500 mt-1 line-clamp-2">
                            {e.verification!.explanation}
                          </p>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {/* Citation preview panel */}
              <div className="bg-white border border-slate-200 rounded-xl p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                  Citation preview
                </h3>
                {!selected || !selected.verification ? (
                  <p className="text-sm text-slate-500">Select a flagged issue to see its citation.</p>
                ) : (
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium text-slate-800">{selected.drug_name}</span>
                      <span
                        className={`text-[10px] uppercase font-semibold px-2 py-0.5 rounded-full border ${flagBadge(
                          selected.verification.status
                        )}`}
                      >
                        {selected.verification.status}
                      </span>
                    </div>
                    <p className="text-sm text-slate-700">{selected.verification.explanation}</p>
                    {selected.verification.cited_passage ? (
                      <blockquote className="mt-2 border-l-4 border-blue-400 bg-blue-50/60 rounded-r-lg px-3 py-2 text-sm text-slate-700">
                        {(selected.verification.cited_section_label ||
                          selected.verification.cited_page_number != null) && (
                          <p className="text-xs font-semibold text-blue-800 mb-1">
                            {[
                              selected.verification.cited_section_label,
                              selected.verification.cited_page_number != null
                                ? `p. ${selected.verification.cited_page_number}`
                                : null,
                              job.reference_document?.filename ?? null,
                            ]
                              .filter(Boolean)
                              .join(" · ")}
                          </p>
                        )}
                        <p className="whitespace-pre-wrap leading-relaxed">
                          {selected.verification.cited_passage}
                        </p>
                      </blockquote>
                    ) : (
                      <p className="text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                        No supporting passage found (explicit unsupported / threshold miss).
                      </p>
                    )}
                  </div>
                )}
              </div>

              {/* All medications list (compact) */}
              {job.entities.length > 0 && (
                <div className="bg-white border border-slate-200 rounded-xl p-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                    All medications
                  </h3>
                  <ul className="divide-y divide-slate-100">
                    {job.entities.map((e) => (
                      <li key={e.id} className="py-2 flex items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setSelectedId(e.id)}
                          className="text-sm text-left text-slate-800 hover:text-blue-700"
                        >
                          {e.drug_name}{" "}
                          <span className="text-slate-400 text-xs">
                            {[e.dose, e.unit].filter(Boolean).join(" ")}
                          </span>
                        </button>
                        {e.verification && (
                          <span
                            className={`text-[10px] uppercase font-semibold px-2 py-0.5 rounded-full border shrink-0 ${flagBadge(
                              e.verification.status
                            )}`}
                          >
                            {e.verification.status}
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
