import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMe, useLogout } from "../hooks/useAuth";
import { JobResponse, jobsApi, jobStreamUrl } from "../api/client";

function focusStageId(stages: JobResponse["stages"]): string | null {
  const running = stages.find((s) => s.status === "running");
  if (running) return running.id;
  const failed = stages.find((s) => s.status === "failed");
  if (failed) return failed.id;
  if (stages.length > 0 && stages.every((s) => s.status === "done")) {
    return stages[stages.length - 1].id;
  }
  const firstPending = stages.find((s) => s.status === "pending");
  return firstPending?.id ?? stages[0]?.id ?? null;
}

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

function stageDuration(stage: JobResponse["stages"][number]): string | null {
  if (stage.started_at && stage.finished_at) {
    return (
      (
        (new Date(stage.finished_at).getTime() - new Date(stage.started_at).getTime()) /
        1000
      ).toFixed(1) + "s"
    );
  }
  if (stage.status === "running") return "…";
  return null;
}

function StageIcon({ status }: { status: string }) {
  if (status === "running") {
    return (
      <span className="inline-block h-3.5 w-3.5 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
    );
  }
  if (status === "done") {
    return <span className="text-green-600 font-bold text-xs leading-none">✓</span>;
  }
  if (status === "failed") {
    return <span className="text-red-600 font-bold text-xs leading-none">✕</span>;
  }
  return <span className="inline-block h-2.5 w-2.5 rounded-full bg-slate-300" />;
}

function PipelineStrip({
  stages,
  selectedId,
  onSelect,
}: {
  stages: JobResponse["stages"];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <ol className="flex items-center w-full gap-0">
      {stages.map((stage, index) => {
        const selected = stage.id === selectedId;
        const isLast = index === stages.length - 1;
        const connectorClass =
          stage.status === "done"
            ? "bg-green-400"
            : stage.status === "failed"
              ? "bg-red-300"
              : stage.status === "running"
                ? "bg-blue-300"
                : "bg-slate-200";

        return (
          <li key={stage.id} className="flex items-center flex-1 min-w-0">
            <button
              type="button"
              onClick={() => onSelect(stage.id)}
              className={`flex-1 min-w-0 border rounded-lg px-1.5 py-2 text-center transition-shadow ${statusClasses(
                stage.status
              )} ${selected ? "ring-2 ring-blue-500 ring-offset-1 shadow-sm" : "hover:ring-1 hover:ring-slate-300"}`}
            >
              <div className="flex justify-center h-4 items-center mb-1">
                <StageIcon status={stage.status} />
              </div>
              <p className="font-medium text-[10px] sm:text-xs leading-tight line-clamp-2">
                {STAGE_LABELS[stage.stage_name] ?? stage.stage_name}
              </p>
            </button>
            {!isLast && (
              <div className={`w-2 sm:w-3 h-0.5 shrink-0 mx-0.5 ${connectorClass}`} aria-hidden />
            )}
          </li>
        );
      })}
    </ol>
  );
}

function StageDetailPanel({ stage }: { stage: JobResponse["stages"][number] }) {
  const duration = stageDuration(stage);
  const isActive = stage.status === "running";

  return (
    <div className={`mt-4 border rounded-xl px-5 py-4 ${statusClasses(stage.status)}`}>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <StageIcon status={stage.status} />
        <h2 className="font-semibold text-sm sm:text-base">
          {STAGE_LABELS[stage.stage_name] ?? stage.stage_name}
        </h2>
        <span className="text-[10px] uppercase tracking-wide px-2 py-0.5 rounded-full border border-current/20 opacity-80">
          {stage.status}
        </span>
        {isActive && (
          <span className="text-xs text-blue-700 font-medium">In progress</span>
        )}
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
        <div>
          <dt className="text-xs opacity-70">Started</dt>
          <dd className="font-medium">{formatTime(stage.started_at)}</dd>
        </div>
        <div>
          <dt className="text-xs opacity-70">Finished</dt>
          <dd className="font-medium">{formatTime(stage.finished_at)}</dd>
        </div>
        <div>
          <dt className="text-xs opacity-70">Duration</dt>
          <dd className="font-medium">{duration ?? "—"}</dd>
        </div>
      </dl>
      {stage.error_message && (
        <p className="mt-3 text-sm text-red-700 bg-red-50/90 border border-red-200 rounded-lg px-3 py-2">
          {stage.error_message}
        </p>
      )}
      {stage.status === "pending" && (
        <p className="mt-3 text-sm opacity-70">This stage has not started yet.</p>
      )}
    </div>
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
  const [selectedStageId, setSelectedStageId] = useState<string | null>(null);
  const followLiveRef = useRef(true);
  const lastFocusRef = useRef<string | null>(null);

  // Initial snapshot (also covers refresh mid-job)
  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setSelectedStageId(null);
    followLiveRef.current = true;
    lastFocusRef.current = null;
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

  // Prefer the live focus stage; keep a manual pick until the focus stage advances
  useEffect(() => {
    if (!job?.stages.length) return;
    const focusId = focusStageId(job.stages);
    if (!focusId) return;

    const focusMoved = lastFocusRef.current !== focusId;
    if (focusMoved) {
      lastFocusRef.current = focusId;
      followLiveRef.current = true;
      setSelectedStageId(focusId);
      return;
    }

    setSelectedStageId((current) => {
      if (current == null) return focusId;
      if (!job.stages.some((s) => s.id === current)) return focusId;
      if (followLiveRef.current) return focusId;
      return current;
    });
  }, [job]);

  function selectStage(id: string) {
    const focusId = job ? focusStageId(job.stages) : null;
    followLiveRef.current = id === focusId;
    setSelectedStageId(id);
  }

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

      <main className="max-w-6xl mx-auto py-10 px-6">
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
              <section className="bg-white border border-slate-200 rounded-xl p-4 sm:p-5">
                <PipelineStrip
                  stages={job.stages}
                  selectedId={selectedStageId}
                  onSelect={selectStage}
                />
                {(() => {
                  const selected =
                    job.stages.find((s) => s.id === selectedStageId) ??
                    job.stages.find((s) => s.id === focusStageId(job.stages));
                  return selected ? <StageDetailPanel stage={selected} /> : null;
                })()}
              </section>
            )}

            {job.status === "failed" && (
              <p className="mt-6 text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                Pipeline failed. Open the failed step above for details.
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
                                    {(v.cited_section_label || v.cited_page_number != null) && (
                                      <span className="not-italic font-medium text-slate-600">
                                        {[
                                          v.cited_section_label,
                                          v.cited_page_number != null
                                            ? `p. ${v.cited_page_number}`
                                            : null,
                                        ]
                                          .filter(Boolean)
                                          .join(" · ")}
                                        :{" "}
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
