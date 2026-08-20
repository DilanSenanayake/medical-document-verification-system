import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMe, useLogout } from "../hooks/useAuth";
import { JobResponse, jobsApi, jobStreamUrl } from "../api/client";

const STAGE_LABELS: Record<string, string> = {
  parsed: "Parsed",
  chunked: "Chunked",
  embedded: "Embedded",
  summarized: "Summarized",
  "key points extracted": "Key points extracted",
  "entities extracted": "Entities extracted",
  verified: "Verified",
  done: "Done",
};

function formatTime(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleTimeString();
  } catch {
    return "—";
  }
}

function statusClasses(status: string): string {
  switch (status) {
    case "done":
      return "bg-green-100 text-green-800 border-green-200";
    case "running":
      return "bg-blue-100 text-blue-800 border-blue-200";
    case "failed":
      return "bg-red-100 text-red-800 border-red-200";
    default:
      return "bg-slate-100 text-slate-600 border-slate-200";
  }
}

function StageRow({
  stage,
}: {
  stage: JobResponse["stages"][number];
}) {
  const duration =
    stage.started_at && stage.finished_at
      ? (
          (new Date(stage.finished_at).getTime() - new Date(stage.started_at).getTime()) /
          1000
        ).toFixed(1) + "s"
      : stage.status === "running"
        ? "…"
        : "—";

  return (
    <li
      className={`flex items-start gap-4 border rounded-xl px-4 py-3 ${statusClasses(stage.status)}`}
    >
      <div className="mt-0.5 shrink-0">
        {stage.status === "running" && (
          <span className="inline-block h-4 w-4 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
        )}
        {stage.status === "done" && (
          <span className="text-green-600 font-bold text-sm">✓</span>
        )}
        {stage.status === "failed" && (
          <span className="text-red-600 font-bold text-sm">✕</span>
        )}
        {stage.status === "pending" && (
          <span className="inline-block h-3 w-3 rounded-full bg-slate-300" />
        )}
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-medium text-sm">
            {STAGE_LABELS[stage.stage_name] ?? stage.stage_name}
          </p>
          <span className="text-xs uppercase tracking-wide opacity-80">{stage.status}</span>
        </div>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs opacity-80">
          <span>Started: {formatTime(stage.started_at)}</span>
          <span>Finished: {formatTime(stage.finished_at)}</span>
          <span>Duration: {duration}</span>
        </div>
        {stage.error_message && (
          <p className="mt-2 text-xs text-red-700 bg-red-50/80 rounded px-2 py-1">
            {stage.error_message}
          </p>
        )}
      </div>
    </li>
  );
}

export default function JobPipelinePage() {
  const { jobId } = useParams<{ jobId: string }>();
  const { data: user } = useMe();
  const logout = useLogout();

  const [job, setJob] = useState<JobResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [streamConnected, setStreamConnected] = useState(false);

  // Initial snapshot (also covers refresh mid-job)
  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    jobsApi
      .get(jobId)
      .then((res) => {
        if (!cancelled) setJob(res.data);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err?.response?.status === 404
              ? "Job not found."
              : "Failed to load job status."
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [jobId]);

  // Live SSE updates (EventSource + ?token= because browsers cannot set Authorization)
  useEffect(() => {
    if (!jobId) return;

    const url = jobStreamUrl(jobId);
    const es = new EventSource(url);
    setStreamConnected(true);

    es.addEventListener("job", (ev) => {
      try {
        setJob(JSON.parse((ev as MessageEvent).data));
        setError(null);
      } catch {
        /* ignore malformed */
      }
    });

    es.addEventListener("complete", (ev) => {
      try {
        setJob(JSON.parse((ev as MessageEvent).data));
      } catch {
        /* ignore */
      }
      es.close();
      setStreamConnected(false);
    });

    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED) {
        setStreamConnected(false);
      }
    };

    return () => {
      es.close();
      setStreamConnected(false);
    };
  }, [jobId]);

  return (
    <div className="min-h-screen bg-slate-50">
      <nav className="bg-white border-b border-slate-200 px-6 py-4 flex items-center justify-between">
        <Link to="/dashboard" className="text-xl font-bold text-blue-700">
          MedVerify
        </Link>
        <div className="flex items-center gap-4">
          <Link to="/upload" className="text-sm text-blue-600 hover:underline">
            New upload
          </Link>
          <span className="text-sm text-slate-600">{user?.email}</span>
          <button
            onClick={logout}
            className="text-sm text-red-500 hover:text-red-700 font-medium"
          >
            Sign out
          </button>
        </div>
      </nav>

      <main className="max-w-2xl mx-auto py-10 px-6">
        <div className="mb-6">
          <h1 className="text-2xl font-semibold text-slate-800">Pipeline progress</h1>
          <p className="text-sm text-slate-500 mt-1 font-mono break-all">
            Job {jobId}
          </p>
        </div>

        {loading && !job && (
          <div className="flex items-center gap-3 text-slate-500 text-sm py-12 justify-center">
            <span className="h-5 w-5 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
            Loading job…
          </div>
        )}

        {error && !job && (
          <div className="bg-red-50 border border-red-200 rounded-xl p-6 text-center">
            <p className="text-red-700 text-sm mb-4">{error}</p>
            <Link to="/upload" className="text-sm text-blue-600 hover:underline">
              Back to upload
            </Link>
          </div>
        )}

        {job && (
          <>
            <div className="mb-6 flex flex-wrap items-center gap-3">
              <span
                className={`text-xs font-semibold uppercase tracking-wide px-2.5 py-1 rounded-full border ${statusClasses(job.status)}`}
              >
                {job.status}
              </span>
              {streamConnected && job.status !== "done" && job.status !== "failed" && (
                <span className="text-xs text-slate-500">Live updates connected</span>
              )}
              {job.primary_document && (
                <span className="text-xs text-slate-500 truncate">
                  Primary: {job.primary_document.filename}
                </span>
              )}
              {job.reference_document && (
                <span className="text-xs text-slate-500 truncate">
                  Reference: {job.reference_document.filename}
                </span>
              )}
            </div>

            {job.stages.length === 0 ? (
              <p className="text-sm text-slate-500 text-center py-8">
                No stages yet — waiting for worker…
              </p>
            ) : (
              <ol className="space-y-3">
                {job.stages.map((stage) => (
                  <StageRow key={stage.id} stage={stage} />
                ))}
              </ol>
            )}

            {job.status === "failed" && (
              <p className="mt-6 text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                Pipeline failed. See the failed stage above for details.
              </p>
            )}

            {job.status === "done" && (
              <div className="mt-8 space-y-6 text-left">
                <div className="flex flex-wrap gap-3">
                  <Link
                    to={`/jobs/${jobId}/review`}
                    className="inline-flex items-center bg-blue-600 hover:bg-blue-700 text-white font-semibold rounded-lg px-5 py-2.5 text-sm transition-colors"
                  >
                    Open document review
                  </Link>
                </div>

                {job.summary && (
                  <section className="bg-white border border-slate-200 rounded-xl p-5">
                    <h2 className="text-sm font-semibold text-slate-800 mb-2">Summary</h2>
                    <p className="text-sm text-slate-600 whitespace-pre-wrap leading-relaxed">
                      {job.summary.summary_text}
                    </p>
                  </section>
                )}

                {job.critical_points && job.critical_points.length > 0 && (
                  <section className="bg-white border border-slate-200 rounded-xl p-5">
                    <h2 className="text-sm font-semibold text-slate-800 mb-3">Critical points</h2>
                    <ul className="space-y-3">
                      {job.critical_points.map((p) => (
                        <li key={p.id} className="text-sm">
                          <p className="text-slate-800 font-medium">{p.text}</p>
                          <p className="text-xs text-slate-500 mt-1 italic">
                            Source: “{p.source_excerpt}”
                          </p>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}

                {job.entities && job.entities.length > 0 && (
                  <section className="bg-white border border-slate-200 rounded-xl p-5">
                    <h2 className="text-sm font-semibold text-slate-800 mb-3">
                      Extracted medications & verification
                    </h2>
                    <ul className="space-y-4">
                      {job.entities.map((e) => {
                        const v = e.verification;
                        const badge =
                          v?.status === "supported"
                            ? "bg-green-100 text-green-800 border-green-200"
                            : v?.status === "contradicted"
                              ? "bg-red-100 text-red-800 border-red-200"
                              : v?.status === "unsupported"
                                ? "bg-amber-100 text-amber-900 border-amber-200"
                                : "bg-slate-100 text-slate-600 border-slate-200";
                        return (
                          <li key={e.id} className="border border-slate-100 rounded-lg p-3">
                            <div className="flex flex-wrap items-center gap-2 mb-1">
                              <span className="font-medium text-sm text-slate-800">{e.drug_name}</span>
                              <span className="text-xs text-slate-500">
                                {[e.dose, e.unit].filter(Boolean).join(" ")}
                                {e.route ? ` · ${e.route}` : ""}
                                {e.frequency ? ` · ${e.frequency}` : ""}
                              </span>
                              {v && (
                                <span
                                  className={`text-[10px] uppercase font-semibold tracking-wide px-2 py-0.5 rounded-full border ${badge}`}
                                >
                                  {v.status}
                                </span>
                              )}
                            </div>
                            {e.indication && (
                              <p className="text-xs text-slate-500 mb-1">Indication: {e.indication}</p>
                            )}
                            {v && (
                              <div className="mt-2 text-xs text-slate-600 space-y-1">
                                <p>{v.explanation}</p>
                                {v.cited_passage && (
                                  <blockquote className="border-l-2 border-blue-300 pl-3 italic text-slate-500">
                                    {v.cited_section_label && (
                                      <span className="not-italic font-medium text-slate-600">
                                        {v.cited_section_label}:{" "}
                                      </span>
                                    )}
                                    {v.cited_passage.length > 280
                                      ? `${v.cited_passage.slice(0, 280)}…`
                                      : v.cited_passage}
                                  </blockquote>
                                )}
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                )}

                {!job.summary && (!job.entities || job.entities.length === 0) && (
                  <p className="text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                    Pipeline finished but no GenAI outputs were stored. Ensure GROQ_API_KEY
                    (or ANTHROPIC_API_KEY) is set and the GenAI stages succeeded.
                  </p>
                )}
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
