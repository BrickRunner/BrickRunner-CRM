import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Calculator,
  CheckCircle2,
  Globe,
  LayoutDashboard,
  OctagonAlert,
  PackageSearch,
  Play,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import {
  api,
  CategoryRule,
  ChinaOfferItem,
  EconomicsSimulateResult,
  extendedApi,
  HealthResponse,
  JobItem,
  MarketProductItem,
  OverviewResponse,
  ProductCategory,
  PublishingBoard,
} from "./api";

type TabId =
  | "overview"
  | "discovery"
  | "sourcing"
  | "economics"
  | "publishing"
  | "monitor";

const CATEGORY_LABELS: Record<ProductCategory, string> = {
  shoes: "Обувь",
  clothing: "Одежда",
  accessories: "Аксессуары",
  theme: "Тематика",
};

const STATUS_STYLE: Record<string, string> = {
  pending: "bg-zinc-800 text-zinc-300 border-zinc-700",
  running: "bg-sky-500/15 text-sky-300 border-sky-500/40",
  completed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  failed: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  stopped: "bg-amber-500/15 text-amber-300 border-amber-500/40",
  NEEDS_HUMAN_INTERVENTION:
    "bg-amber-500/20 text-amber-200 border-amber-400/60",
};

export function App() {
  const [tab, setTab] = useState<TabId>("overview");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [categories, setCategories] = useState<CategoryRule[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [products, setProducts] = useState<MarketProductItem[]>([]);
  const [sourcing, setSourcing] = useState<ChinaOfferItem[]>([]);
  const [publishing, setPublishing] = useState<PublishingBoard>({
    drafts: [],
    listings: [],
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [category, setCategory] = useState<ProductCategory>("shoes");
  const [theme, setTheme] = useState("");
  const [keywordsText, setKeywordsText] = useState("");
  const [target, setTarget] = useState<"avito" | "1688" | "taobao">("avito");
  const [priority, setPriority] = useState(20);

  // Economics simulator state (BrickRunner default: 13*price + 4*price + 20)
  const [priceCny, setPriceCny] = useState(100);
  const [exchangeRate, setExchangeRate] = useState(13);
  const [sellingPrice, setSellingPrice] = useState(3000);
  const [chinaLogistics, setChinaLogistics] = useState(0);
  const [intlLogistics, setIntlLogistics] = useState(420);
  const [econResult, setEconResult] = useState<EconomicsSimulateResult | null>(
    null
  );

  const loadAll = useCallback(async () => {
    try {
      const [h, ov, cats, jobList, prodList, srcList, pubBoard] =
        await Promise.all([
          api.health(),
          api.overview(),
          api.categories(),
          api.jobs(),
          extendedApi.products(),
          extendedApi.sourcing(),
          extendedApi.publishing(),
        ]);
      setHealth(h);
      setOverview(ov);
      setCategories(cats);
      setJobs(jobList);
      setProducts(prodList);
      setSourcing(srcList);
      setPublishing(pubBoard);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка загрузки данных");
    }
  }, []);

  const runEconomicsSim = useCallback(async () => {
    try {
      const res = await extendedApi.simulateEconomics({
        price_cny: priceCny,
        exchange_rate: exchangeRate,
        target_selling_price_rub: sellingPrice,
        china_logistics_rub: chinaLogistics,
        international_logistics_rub: intlLogistics,
      });
      setEconResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка расчёта экономики");
    }
  }, [priceCny, exchangeRate, sellingPrice, chinaLogistics, intlLogistics]);

  useEffect(() => {
    void loadAll();
    void runEconomicsSim();
    const timer = setInterval(() => void loadAll(), 4000);
    return () => clearInterval(timer);
  }, [loadAll, runEconomicsSim]);

  const emergencyStop =
    overview?.emergency_stop ?? health?.emergency_stop ?? false;

  const handleToggleEmergencyStop = async () => {
    setBusy(true);
    try {
      await api.setEmergencyStop(!emergencyStop);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка переключения Stop");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateJob = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const keywords = keywordsText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      await api.createJob({
        category,
        theme: theme.trim(),
        keywords,
        target,
        priority,
      });
      setKeywordsText("");
      await loadAll();
      setTab("monitor");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Не удалось создать задачу"
      );
    } finally {
      setBusy(false);
    }
  };

  const handleResume = async (jobId: string) => {
    setBusy(true);
    try {
      await api.resumeJob(jobId);
      await loadAll();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Не удалось возобновить задачу"
      );
    } finally {
      setBusy(false);
    }
  };

  const handleDryRunPublish = async (productId: string) => {
    setBusy(true);
    try {
      await extendedApi.publishDryRun(productId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка публикации");
    } finally {
      setBusy(false);
    }
  };

  const handleAnalyzeProduct = async (productId: string) => {
    setBusy(true);
    try {
      const res = await extendedApi.analyzeProduct(productId);
      if (res.status === "NEEDS_HUMAN_INTERVENTION") {
        setError(res.message || "1688/Taobao требует вход в браузере Aside.");
      } else {
        setError(null);
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка анализа товара");
    } finally {
      setBusy(false);
    }
  };

  const interventionJobs = jobs.filter(
    (j) => j.status === "NEEDS_HUMAN_INTERVENTION"
  );

  const navTabs: Array<{ id: TabId; label: string; icon: React.ReactNode }> = [
    {
      id: "overview",
      label: "Overview",
      icon: <LayoutDashboard className="h-4 w-4" />,
    },
    {
      id: "discovery",
      label: `Discovery (${products.length})`,
      icon: <PackageSearch className="h-4 w-4" />,
    },
    {
      id: "sourcing",
      label: `China Sourcing (${sourcing.length})`,
      icon: <Globe className="h-4 w-4" />,
    },
    {
      id: "economics",
      label: "Economics",
      icon: <Calculator className="h-4 w-4" />,
    },
    {
      id: "publishing",
      label: `Publishing (${publishing.listings.length})`,
      icon: <Send className="h-4 w-4" />,
    },
    {
      id: "monitor",
      label: `Agent Monitor (${jobs.length})`,
      icon: <Activity className="h-4 w-4" />,
    },
  ];

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100">
      <header className="border-b border-zinc-800/80 bg-zinc-900/60 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div>
            <div className="flex items-center gap-2 text-xs uppercase tracking-widest text-emerald-400">
              <Sparkles className="h-3.5 w-3.5" />
              BrickRunner CRM · Localhost
            </div>
            <h1 className="text-xl font-semibold tracking-tight">
              Product Hunter (BRPH)
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span className="rounded-full border border-zinc-800 bg-zinc-900 px-3 py-1 text-xs text-zinc-300">
              DB: {health?.database ?? "..."} · Redis: {health?.redis ?? "..."}
            </span>
            <button
              type="button"
              onClick={() => void loadAll()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Обновить
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleToggleEmergencyStop()}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                emergencyStop
                  ? "bg-emerald-600 text-white hover:bg-emerald-500"
                  : "bg-rose-600 text-white hover:bg-rose-500"
              }`}
            >
              <OctagonAlert className="h-4 w-4" />
              {emergencyStop ? "Снять Emergency Stop" : "Emergency Stop"}
            </button>
          </div>
        </div>

        <nav className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-6 pb-2">
          {navTabs.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                tab === item.id
                  ? "bg-zinc-800 text-emerald-300"
                  : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
              }`}
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </nav>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 py-6">
        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {error}
          </div>
        )}

        {emergencyStop && (
          <div className="flex items-center gap-3 rounded-xl border border-rose-500/50 bg-rose-950/50 px-4 py-3 text-sm text-rose-200">
            <ShieldAlert className="h-5 w-5 shrink-0 text-rose-400" />
            <span>
              <strong>Emergency Stop активен:</strong> запуск новых и выполнение
              текущих браузерных задач заблокированы.
            </span>
          </div>
        )}

        {interventionJobs.length > 0 && (
          <div className="rounded-xl border border-amber-500/50 bg-amber-950/40 p-4">
            <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-amber-200">
              <AlertTriangle className="h-4 w-4 text-amber-400" />
              Требуется ручное подтверждение ({interventionJobs.length})
            </div>
            <div className="space-y-2">
              {interventionJobs.map((job) => (
                <div
                  key={job.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/30 bg-zinc-900/70 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-mono text-amber-300">
                      {job.config.aside_session_id || job.id.slice(0, 8)}
                    </span>{" "}
                    — {job.error || "CAPTCHA / проверка входа в браузере"}
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleResume(job.id)}
                    className="inline-flex items-center gap-1 rounded-md bg-amber-500 px-3 py-1 font-semibold text-zinc-950 hover:bg-amber-400"
                  >
                    <Play className="h-3.5 w-3.5" />
                    Продолжить после проверки
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === "overview" && (
          <>
            <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                { label: "Найдено товаров", value: overview?.total_products ?? 0 },
                { label: "Поставщиков", value: overview?.total_suppliers ?? 0 },
                { label: "Готово карточек", value: overview?.ready_listings ?? 0 },
                { label: "Опубликовано", value: overview?.published_listings ?? 0 },
                { label: "В работе", value: overview?.running_jobs ?? 0 },
                { label: "Ждут человека", value: overview?.intervention_jobs ?? 0 },
                { label: "Ошибок", value: overview?.failed_jobs ?? 0 },
                { label: "Режим CLI", value: "Aside Guard" },
              ].map((stat) => (
                <div
                  key={stat.label}
                  className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-4"
                >
                  <div className="text-xs text-zinc-400">{stat.label}</div>
                  <div className="mt-1 text-2xl font-semibold tracking-tight">
                    {stat.value}
                  </div>
                </div>
              ))}
            </section>

            <section className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-5">
              <h2 className="mb-4 text-base font-semibold">
                Запуск поиска (Aside CLI)
              </h2>
              <form
                onSubmit={handleCreateJob}
                className="grid gap-4 md:grid-cols-2"
              >
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-zinc-400">
                    Категория
                  </label>
                  <div className="grid grid-cols-2 gap-2">
                    {(
                      ["shoes", "clothing", "accessories", "theme"] as ProductCategory[]
                    ).map((cat) => {
                      const rule = categories.find((c) => c.category === cat);
                      const active = category === cat;
                      return (
                        <button
                          key={cat}
                          type="button"
                          onClick={() => setCategory(cat)}
                          className={`rounded-lg border px-3 py-2 text-left text-xs transition ${
                            active
                              ? "border-emerald-500 bg-emerald-500/15 text-emerald-200"
                              : "border-zinc-800 bg-zinc-950/60 text-zinc-300 hover:border-zinc-700"
                          }`}
                        >
                          <div className="font-semibold">
                            {CATEGORY_LABELS[cat]}
                          </div>
                          {rule && (
                            <div className="text-[11px] text-zinc-400">
                              Мин. маржа {rule.min_margin_percent}%
                            </div>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-zinc-400">
                      Тематика / ниша
                    </label>
                    <input
                      type="text"
                      value={theme}
                      onChange={(e) => setTheme(e.target.value)}
                      placeholder="Например: трейлраннинг, Gorpcore, бег"
                      className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-emerald-500 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-zinc-400">
                      Ключевые слова (через запятую)
                    </label>
                    <input
                      type="text"
                      value={keywordsText}
                      onChange={(e) => setKeywordsText(e.target.value)}
                      placeholder="Asics Gel-Kayano, ветровка, беговой пояс"
                      className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-emerald-500 focus:outline-none"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <select
                      value={target}
                      onChange={(e) =>
                        setTarget(e.target.value as "avito" | "1688" | "taobao")
                      }
                      className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100"
                    >
                      <option value="avito">Avito</option>
                      <option value="1688">1688</option>
                      <option value="taobao">Taobao</option>
                    </select>
                    <select
                      value={priority}
                      onChange={(e) => setPriority(Number(e.target.value))}
                      className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100"
                    >
                      <option value={0}>P0 (Recovery)</option>
                      <option value={10}>P1 (Кандидат)</option>
                      <option value={20}>P2 (Поиск)</option>
                      <option value={30}>P3 (Аналитика)</option>
                    </select>
                  </div>
                  <button
                    type="submit"
                    disabled={busy || emergencyStop}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    <Play className="h-4 w-4" />
                    Поставить задачу в очередь
                  </button>
                </div>
              </form>
            </section>

            {products.length > 0 && (
              <section className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-5">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-base font-semibold">
                    Последние найденные товары ({products.length})
                  </h2>
                  <button
                    type="button"
                    onClick={() => setTab("discovery")}
                    className="text-xs font-medium text-emerald-400 hover:underline"
                  >
                    Открыть все в Discovery →
                  </button>
                </div>
                <div className="space-y-2">
                  {products.slice(0, 6).map((p) => (
                    <div
                      key={p.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-sm"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium">{p.title}</div>
                        <div className="text-xs text-zinc-400">
                          {CATEGORY_LABELS[p.category]} ·{" "}
                          <a
                            href={p.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-emerald-400 hover:underline"
                          >
                            Открыть на Avito
                          </a>
                        </div>
                      </div>
                      <span className="font-mono text-sm font-semibold text-emerald-300">
                        {p.reference_price ? `${p.reference_price} ₽` : "—"}
                      </span>
                    </div>
                  ))}
                </div>
              </section>
            )}
          </>
        )}

        {tab === "discovery" && (
          <section className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-5">
            <h2 className="mb-4 text-base font-semibold">
              Product Discovery (Avito)
            </h2>
            {products.length === 0 ? (
              <div className="text-sm text-zinc-500">
                Товары пока не найдены.
              </div>
            ) : (
              <div className="space-y-2">
                {products.map((p) => (
                  <div
                    key={p.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-sm"
                  >
                    <div>
                      <div className="font-medium">{p.title}</div>
                      <div className="text-xs text-zinc-400">
                        {CATEGORY_LABELS[p.category]} · {p.brand || "Без бренда"}{" "}
                        {p.model || ""} ·{" "}
                        <a
                          href={p.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-emerald-400 hover:underline"
                        >
                          Источник
                        </a>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-xs text-zinc-300">
                        {p.reference_price ? `${p.reference_price} ₽` : "—"}
                      </span>
                      <span className="rounded border border-zinc-700 bg-zinc-800 px-2 py-0.5 text-xs">
                        {p.status}
                      </span>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleAnalyzeProduct(p.id)}
                        className="rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                      >
                        Китай + Анализ
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {tab === "sourcing" && (
          <section className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-5">
            <h2 className="mb-4 text-base font-semibold">
              China Sourcing (1688 / Taobao)
            </h2>
            {sourcing.length === 0 ? (
              <div className="text-sm text-zinc-500">
                Китайские предложения пока не собраны.
              </div>
            ) : (
              <div className="space-y-2">
                {sourcing.map((s) => (
                  <div
                    key={s.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-sm"
                  >
                    <div>
                      <div className="font-medium">{s.title}</div>
                      <div className="text-xs text-zinc-400">
                        {s.platform.toUpperCase()} · MOQ: {s.moq} ·{" "}
                        <a
                          href={s.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-emerald-400 hover:underline"
                        >
                          Ссылка
                        </a>
                      </div>
                    </div>
                    <span className="font-mono text-sm font-semibold text-emerald-300">
                      {s.price} {s.currency}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {tab === "economics" && (
          <section className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-5">
              <h2 className="mb-4 text-base font-semibold">
                Profit Engine (Decimal)
              </h2>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <label className="space-y-1">
                  <span className="text-zinc-400">Цена в Китае (CNY)</span>
                  <input
                    type="number"
                    value={priceCny}
                    onChange={(e) => setPriceCny(Number(e.target.value))}
                    className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-zinc-400">Курс CNY/RUB</span>
                  <input
                    type="number"
                    step="0.1"
                    value={exchangeRate}
                    onChange={(e) => setExchangeRate(Number(e.target.value))}
                    className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-zinc-400">Цена продажи (RUB)</span>
                  <input
                    type="number"
                    value={sellingPrice}
                    onChange={(e) => setSellingPrice(Number(e.target.value))}
                    className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-zinc-400">Логистика РФ + Китай (RUB)</span>
                  <input
                    type="number"
                    value={chinaLogistics + intlLogistics}
                    onChange={(e) => {
                      setChinaLogistics(0);
                      setIntlLogistics(Number(e.target.value));
                    }}
                    className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm"
                  />
                </label>
              </div>
              <button
                type="button"
                onClick={() => void runEconomicsSim()}
                className="mt-4 w-full rounded-lg bg-emerald-600 py-2 text-sm font-semibold hover:bg-emerald-500"
              >
                Рассчитать экономику
              </button>
            </div>

            <div className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-5">
              <h2 className="mb-4 text-base font-semibold">
                Результат и сценарии курса
              </h2>
              {econResult && (
                <div className="space-y-4 text-sm">
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-lg bg-zinc-950 p-3">
                      <div className="text-xs text-zinc-400">Себестоимость</div>
                      <div className="text-lg font-semibold">
                        {econResult.total_cost_rub} ₽
                      </div>
                    </div>
                    <div className="rounded-lg bg-zinc-950 p-3">
                      <div className="text-xs text-zinc-400">Чистая прибыль</div>
                      <div className="text-lg font-semibold text-emerald-400">
                        {econResult.net_profit_rub} ₽ ({econResult.margin_percent}%)
                      </div>
                    </div>
                  </div>
                  <div className="text-xs text-zinc-400">
                    Мин. цена продажи под маржу 25%:{" "}
                    <strong className="text-zinc-200">
                      {econResult.min_selling_price_rub} ₽
                    </strong>
                  </div>
                  <div className="space-y-1 text-xs">
                    {econResult.scenarios.map((sc) => (
                      <div
                        key={sc.rate_shift_percent}
                        className="flex justify-between rounded bg-zinc-950/70 px-3 py-1.5 font-mono"
                      >
                        <span>
                          Курс {sc.exchange_rate} ({sc.rate_shift_percent}%)
                        </span>
                        <span>
                          {sc.net_profit_rub} ₽ ({sc.margin_percent}%)
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </section>
        )}

        {tab === "publishing" && (
          <section className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-5">
            <h2 className="mb-4 text-base font-semibold">
              Publishing (Dry Run & Live)
            </h2>
            {publishing.drafts.length === 0 ? (
              <div className="text-sm text-zinc-500">
                Готовых черновиков пока нет.
              </div>
            ) : (
              <div className="space-y-2">
                {publishing.drafts.map((d) => (
                  <div
                    key={d.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-sm"
                  >
                    <div>
                      <div className="font-medium">{d.title}</div>
                      <div className="text-xs text-zinc-400">
                        {d.price} {d.currency} · {d.validation_status}
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={busy || d.validation_status !== "READY"}
                      onClick={() => void handleDryRunPublish(d.market_product_id)}
                      className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold hover:bg-emerald-500 disabled:opacity-40"
                    >
                      Dry Run Publish
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {tab === "monitor" && (
          <section className="rounded-xl border border-zinc-800/80 bg-zinc-900/50 p-5">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-emerald-400" />
                <h2 className="text-base font-semibold">Agent Monitor</h2>
              </div>
              <span className="text-xs text-zinc-400">
                1 активная сессия · автообновление 4с
              </span>
            </div>

            {jobs.length === 0 ? (
              <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-zinc-800 py-12 text-center text-sm text-zinc-500">
                <CheckCircle2 className="mb-2 h-6 w-6 text-zinc-600" />
                Задач пока нет.
              </div>
            ) : (
              <div className="space-y-2.5">
                {jobs.map((job) => {
                  const cat = job.config.input?.category;
                  const badge =
                    STATUS_STYLE[job.status] ||
                    "bg-zinc-800 text-zinc-300 border-zinc-700";
                  return (
                    <div
                      key={job.id}
                      className="rounded-lg border border-zinc-800/90 bg-zinc-950/60 p-3.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span
                            className={`rounded-md border px-2 py-0.5 text-[11px] font-medium ${badge}`}
                          >
                            {job.status}
                          </span>
                          <span className="text-sm font-medium">
                            {job.config.target?.toUpperCase() || "AVITO"} ·{" "}
                            {cat ? CATEGORY_LABELS[cat] : job.job_type}
                          </span>
                          {job.config.input?.theme && (
                            <span className="rounded bg-zinc-800 px-2 py-0.5 text-xs text-zinc-300">
                              {job.config.input.theme}
                            </span>
                          )}
                        </div>
                        <span className="font-mono text-xs text-zinc-500">
                          P{Math.floor(job.priority / 10)} ·{" "}
                          {new Date(job.created_at).toLocaleTimeString("ru-RU")}
                        </span>
                      </div>
                      {job.error && (
                        <div className="mt-2 text-xs text-rose-300">
                          {job.error}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
