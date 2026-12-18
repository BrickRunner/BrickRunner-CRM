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


export interface MarketProductItem {
  id: string;
  brand: string | null;
  model: string | null;
  category: ProductCategory;
  title: string;
  reference_price: string | null;
  currency: string;
  source: string;
  source_url: string;
  market_score: string | null;
  status: string;
  created_at: string;
}

export interface ChinaOfferItem {
  id: string;
  market_product_id: string;
  platform: string;
  source_url: string;
  title: string;
  price: string;
  currency: string;
  moq: number;
  last_checked_at: string;
}

export interface EconomicsSimulateResult {
  purchase_cost_rub: string;
  total_cost_rub: string;
  marketplace_fees_rub: string;
  taxes_rub: string;
  return_reserve_rub: string;
  net_profit_rub: string;
  margin_percent: string;
  min_selling_price_rub: string;
  scenarios: Array<{
    rate_shift_percent: string;
    exchange_rate: string;
    total_cost_rub: string;
    net_profit_rub: string;
    margin_percent: string;
  }>;
}

export interface PublishingBoard {
  drafts: Array<{
    id: string;
    market_product_id: string;
    title: string;
    category: string;
    price: string;
    currency: string;
    validation_status: string;
    created_at: string;
  }>;
  listings: Array<{
    id: string;
    market_product_id: string;
    source_url: string | null;
    external_listing_id: string | null;
    status: string;
    published_at: string | null;
  }>;
}

export const extendedApi = {
  products: () => request<MarketProductItem[]>("/api/products?limit=50"),
  sourcing: () => request<ChinaOfferItem[]>("/api/sourcing?limit=50"),
  publishing: () => request<PublishingBoard>("/api/publishing"),
  publishDryRun: (productId: string) =>
    request<{ listing_id: string; status: string }>(
      `/api/products/${productId}/publish?dry_run=true`,
      { method: "POST" }
    ),
  analyzeProduct: (productId: string) =>
    request<{
      status: string;
      message?: string;
      offers_found: number;
      best_offer_cny?: string;
      evaluation?: Record<string, string>;
    }>(`/api/products/${productId}/analyze`, { method: "POST" }),
  simulateEconomics: (payload: {
    price_cny: number;
    exchange_rate: number;
    target_selling_price_rub: number;
    china_logistics_rub: number;
    international_logistics_rub: number;
  }) =>
    request<EconomicsSimulateResult>("/api/economics/simulate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};


export interface ComparisonRow {
  product_id: string;
  title: string;
  category: ProductCategory;
  status: string;
  avito_url: string;
  avito_image: string | null;
  russia_price_rub: string | null;
  china_offer_id: string | null;
  china_platform: string | null;
  china_title: string | null;
  china_url: string | null;
  china_image: string | null;
  china_price_cny: string | null;
  china_offers_count: number;
  best_1688_price_cny: string | null;
  best_1688_url: string | null;
  best_taobao_price_cny: string | null;
  best_taobao_url: string | null;
  china_cost_rub: string | null;
  gross_spread_rub: string | null;
  net_profit_rub: string | null;
  margin_percent: string | null;
}

export const comparisonApi = {
  list: () => request<ComparisonRow[]>("/api/comparison?limit=50"),
  removeProduct: (productId: string) =>
    request<{ deleted: boolean }>(`/api/products/${productId}`, {
      method: "DELETE",
    }),
};
