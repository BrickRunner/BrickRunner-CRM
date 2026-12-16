export type ProductCategory = "shoes" | "clothing" | "accessories" | "theme";

export interface HealthResponse {
  status: string;
  database: string;
  redis: string;
  emergency_stop: boolean;
}

export interface CategoryRule {
  category: ProductCategory;
  min_margin_percent: string;
  require_brand_proof: boolean;
  theme_label: string;
}

export interface OverviewResponse {
  total_products: number;
  total_suppliers: number;
  ready_listings: number;
  published_listings: number;
  failed_jobs: number;
  intervention_jobs: number;
  running_jobs: number;
  emergency_stop: boolean;
}

export interface JobItem {
  id: string;
  job_type: string;
  status: string;
  priority: number;
  config: {
    agent?: string;
    target?: string;
    aside_session_id?: string;
    input?: {
      category?: ProductCategory;
      theme?: string;
      keywords?: string[];
    };
  };
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  created_at: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  categories: () => request<CategoryRule[]>("/api/categories"),
  overview: () => request<OverviewResponse>("/api/overview"),
  jobs: () => request<JobItem[]>("/api/jobs?limit=30"),
  createJob: (payload: {
    category: ProductCategory;
    theme: string;
    keywords: string[];
    target: "avito" | "1688" | "taobao";
    priority: number;
  }) =>
    request<JobItem>("/api/jobs", {
      method: "POST",
      body: JSON.stringify({
        job_type: "market_scan",
        ...payload,
      }),
    }),
  resumeJob: (jobId: string, prompt = "Continue after manual verification") =>
    request<JobItem>(`/api/jobs/${jobId}/resume`, {
      method: "POST",
      body: JSON.stringify({ prompt }),
    }),
  setEmergencyStop: (enabled: boolean) =>
    request<{ emergency_stop: boolean }>("/api/safety/emergency-stop", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
};
