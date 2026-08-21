import axios from "axios";

const API_ORIGIN = import.meta.env.VITE_API_URL || "";
const BASE_URL = API_ORIGIN ? `${API_ORIGIN}/api/v1` : "/api/v1";

export const apiClient = axios.create({
  baseURL: BASE_URL,
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (res) => res,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem("access_token");
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);

export interface AuthResponse {
  access_token: string;
  token_type: string;
}

export interface UserResponse {
  id: string;
  email: string;
  created_at: string;
}

export interface StageResponse {
  id: string;
  stage_name: string;
  status: "pending" | "running" | "done" | "failed";
  started_at: string | null;
  finished_at: string | null;
  error_message: string | null;
}

export interface DocumentBrief {
  id: string;
  filename: string;
  kind: string;
}

export interface SummaryBrief {
  summary_text: string;
}

export interface CriticalPointBrief {
  id: string;
  text: string;
  source_excerpt: string;
}

export interface VerificationBrief {
  id: string;
  status: "supported" | "contradicted" | "unsupported" | string;
  explanation: string;
  confidence: number | null;
  cited_chunk_id: string | null;
  cited_passage: string | null;
  cited_section_label: string | null;
  cited_page_number: number | null;
}

export interface EntityBrief {
  id: string;
  drug_name: string;
  dose: string | null;
  unit: string | null;
  route: string | null;
  frequency: string | null;
  duration: string | null;
  indication: string | null;
  source_page: number | null;
  verification: VerificationBrief | null;
}

export interface JobResponse {
  id: string;
  status: "pending" | "running" | "done" | "failed";
  created_at: string;
  primary_document: DocumentBrief | null;
  reference_document: DocumentBrief | null;
  stages: StageResponse[];
  summary: SummaryBrief | null;
  critical_points: CriticalPointBrief[];
  entities: EntityBrief[];
  primary_text: string | null;
}

export interface UploadResponse {
  job_id: string;
}

export const authApi = {
  signup: (email: string, password: string) =>
    apiClient.post<AuthResponse>("/auth/signup", { email, password }),
  login: (email: string, password: string) =>
    apiClient.post<AuthResponse>("/auth/login", { email, password }),
  me: () => apiClient.get<UserResponse>("/auth/me"),
};

export const documentsApi = {
  upload: (primary: File, reference: File) => {
    const form = new FormData();
    form.append("primary", primary);
    form.append("reference", reference);
    return apiClient.post<UploadResponse>("/documents/upload", form);
  },
};

export const jobsApi = {
  get: (jobId: string) => apiClient.get<JobResponse>(`/jobs/${jobId}`),
};

/** Build SSE URL with token query (EventSource cannot set Authorization). */
export function jobStreamUrl(jobId: string): string {
  const token = localStorage.getItem("access_token") ?? "";
  const base = API_ORIGIN || window.location.origin;
  const url = new URL(`${base}/api/v1/jobs/${jobId}/stream`);
  url.searchParams.set("token", token);
  return url.toString();
}

export const ALLOWED_EXTENSIONS = [".pdf", ".docx"];

export function isAllowedDocument(file: File): boolean {
  const name = file.name.toLowerCase();
  return ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext));
}
