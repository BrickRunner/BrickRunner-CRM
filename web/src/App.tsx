import { useCallback, useEffect, useState } from "react";
import {
  api,
  CategoryRule,
  ChinaOfferItem,
  comparisonApi,
  ComparisonRow,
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

function fmtRub(val: string | null): string {
  if (!val) return "—";
  const num = Number(val);
  if (Number.isNaN(num)) return `${val} ₽`;
  return `${num.toLocaleString("ru-RU", { minimumFractionDigits: 0, maximumFractionDigits: 2 })} ₽`;
}

export function App() {
  const [tab, setTab] = useState<TabId>("overview");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [categories, setCategories] = useState<CategoryRule[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [products, setProducts] = useState<MarketProductItem[]>([]);
  const [sourcing, setSourcing] = useState<ChinaOfferItem[]>([]);
  const [comparison, setComparison] = useState<ComparisonRow[]>([]);
  const [publishing, setPublishing] = useState<PublishingBoard>({
    drafts: [],
    listings: [],
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [category, setCategory] = useState<ProductCategory>("clothing");
  const [theme, setTheme] = useState("бег");
  const [keywordsText, setKeywordsText] = useState("");
  const [target, setTarget] = useState<"avito" | "1688" | "taobao">("avito");
  const [priority, setPriority] = useState(10);

  // Economics simulator (BrickRunner: 13*price + 4*price + 20)
  const [priceCny, setPriceCny] = useState(19);
  const [exchangeRate, setExchangeRate] = useState(13);
  const [sellingPrice, setSellingPrice] = useState(1171);
  const [chinaLogistics, setChinaLogistics] = useState(0);
  const [intlLogistics, setIntlLogistics] = useState(96);
  const [econResult, setEconResult] = useState<EconomicsSimulateResult | null>(
    null
  );

  const loadAll = useCallback(async () => {
    try {
      const [h, ov, cats, jobList, prodList, srcList, pubBoard, compList] =
        await Promise.all([
          api.health(),
          api.overview(),
          api.categories(),
          api.jobs(),
          extendedApi.products(),
          extendedApi.sourcing(),
          extendedApi.publishing(),
          comparisonApi.list(),
        ]);
      setHealth(h);
      setOverview(ov);
      setCategories(cats);
      setJobs(jobList);
      setProducts(prodList);
      setSourcing(srcList);
      setPublishing(pubBoard);
      setComparison(compList);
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
    const timer = setInterval(() => void loadAll(), 5000);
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

  const handleDeleteProduct = async (productId: string) => {
    setBusy(true);
    try {
      await comparisonApi.removeProduct(productId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Не удалось удалить товар");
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

  const interventionJobs = jobs.filter(
    (j) => j.status === "NEEDS_HUMAN_INTERVENTION"
  );

  const navTabs: Array<{ id: TabId; label: string }> = [
    { id: "overview", label: "Сводка и Таблица" },
    { id: "discovery", label: `Avito (${products.length})` },
    { id: "sourcing", label: `Китай (${sourcing.length})` },
    { id: "economics", label: "Калькулятор" },
    { id: "publishing", label: `Публикации (${publishing.listings.length})` },
    { id: "monitor", label: `Агенты (${jobs.length})` },
  ];

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--fg)]">
      {/* Top Bar */}
      <header className="border-b border-[var(--border)] bg-[var(--surface)]">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-3.5">
          <div className="flex items-baseline gap-4">
            <h1 className="text-lg font-bold tracking-tight uppercase">
              BrickRunner CRM
            </h1>
            <span className="text-xs font-medium text-[var(--muted)]">
              Product Hunter · Aside REPL · Localhost
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span className="font-mono-num border border-[var(--border)] bg-[var(--surface-alt)] px-2.5 py-1">
              DB:{health?.database ?? "..."} / REDIS:{health?.redis ?? "..."}
            </span>
            <button
              type="button"
              onClick={() => void loadAll()}
              className="border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 font-medium hover:bg-[var(--surface-alt)]"
            >
              Обновить
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleToggleEmergencyStop()}
              className={`px-3 py-1.5 font-semibold text-white transition ${
                emergencyStop
                  ? "bg-[var(--ok)] hover:opacity-90"
                  : "bg-[var(--accent)] hover:opacity-90"
              }`}
            >
              {emergencyStop ? "Снять Emergency Stop" : "Emergency Stop"}
            </button>
          </div>
        </div>

        <nav className="mx-auto flex max-w-7xl border-t border-[var(--border)] px-6">
          {navTabs.map((item) => {
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`border-b-2 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider transition ${
                  active
                    ? "border-[var(--accent)] text-[var(--fg)]"
                    : "border-transparent text-[var(--muted)] hover:text-[var(--fg)]"
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </nav>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-6 py-6">
        {error && (
          <div className="border-l-4 border-[var(--accent)] bg-[var(--surface)] px-4 py-3 text-sm text-[var(--accent)] shadow-xs">
            {error}
          </div>
        )}

        {emergencyStop && (
          <div className="border border-[var(--accent)] bg-[var(--surface)] px-4 py-3 text-sm font-medium text-[var(--accent)]">
            EMERGENCY STOP АКТИВЕН: запуск новых и выполнение браузерных задач заблокированы.
          </div>
        )}

        {interventionJobs.length > 0 && (
          <div className="border border-[var(--warn)] bg-[var(--surface)] p-4">
            <div className="mb-2 text-xs font-bold uppercase tracking-wider text-[var(--warn)]">
              Требуется ручное подтверждение в браузере ({interventionJobs.length})
            </div>
            <div className="space-y-2">
              {interventionJobs.map((job) => (
                <div
                  key={job.id}
                  className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border)] bg-[var(--surface-alt)] px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-mono-num font-semibold">
                      {job.config.aside_session_id || job.id.slice(0, 8)}
                    </span>{" "}
                    — {job.error || "CAPTCHA / проверка входа"}
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleResume(job.id)}
                    className="bg-[var(--fg)] px-3 py-1 font-semibold text-white hover:opacity-90"
                  >
                    Продолжить
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === "overview" && (
          <>
            {/* KPI Strip */}
            <section className="grid grid-cols-2 border border-[var(--border)] bg-[var(--surface)] sm:grid-cols-4 lg:grid-cols-7">
              {[
                { label: "Товары Avito", value: overview?.total_products ?? 0 },
                { label: "Офферы Китай", value: sourcing.length },
                { label: "Поставщики", value: overview?.total_suppliers ?? 0 },
                { label: "Готово", value: overview?.ready_listings ?? 0 },
                { label: "Опубликовано", value: overview?.published_listings ?? 0 },
                { label: "В работе", value: overview?.running_jobs ?? 0 },
                { label: "Ошибки", value: overview?.failed_jobs ?? 0 },
              ].map((stat, idx) => (
                <div
                  key={stat.label}
                  className={`p-3.5 ${idx > 0 ? "border-t border-[var(--border)] sm:border-t-0 sm:border-l" : ""}`}
                >
                  <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">
                    {stat.label}
                  </div>
                  <div className="font-mono-num mt-1 text-2xl font-bold">
                    {stat.value}
                  </div>
                </div>
              ))}
            </section>

            {/* Primary Comparison Table: Russia vs China + Margin */}
            <section className="border border-[var(--border)] bg-[var(--surface)]">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-alt)] px-4 py-3">
                <div>
                  <h2 className="text-sm font-bold uppercase tracking-wider">
                    Сводная таблица: Россия (Avito) vs Китай (1688/Taobao)
                  </h2>
                  <p className="text-xs text-[var(--muted)]">
                    Себестоимость: 13 × цена CNY + 4 × цена CNY + 20 ₽ · Комиссия 5% · Налог 6% · Резерв 2%
                  </p>
                </div>
                <span className="font-mono-num text-xs text-[var(--muted)]">
                  Позиций: {comparison.length}
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border)] bg-[var(--surface-alt)] text-[11px] uppercase tracking-wider text-[var(--muted)]">
                      <th className="px-4 py-2.5 font-semibold">Товар (Avito)</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Цена РФ</th>
                      <th className="px-4 py-2.5 font-semibold">Китай (1688 / Taobao)</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Цена CNY</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Себестоимость</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Зазор (брутто)</th>
                      <th className="px-3 py-2.5 text-right font-semibold">Прибыль / Маржа</th>
                      <th className="px-4 py-2.5 text-right font-semibold">Действие</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {comparison.length === 0 ? (
                      <tr>
                        <td
                          colSpan={8}
                          className="px-4 py-8 text-center text-[var(--muted)]"
                        >
                          Товаров пока нет. Запустите поиск ниже.
                        </td>
                      </tr>
                    ) : (
                      comparison.map((row) => {
                        const marginNum = row.margin_percent
                          ? Number(row.margin_percent)
                          : null;
                        return (
                          <tr
                            key={row.product_id}
                            className="hover:bg-[var(--surface-alt)]/60"
                          >
                            <td className="max-w-xs px-4 py-3 align-top">
                              <div className="flex items-start gap-2.5">
                                {row.avito_image && (
                                  <img
                                    src={row.avito_image}
                                    alt={row.title}
                                    className="h-12 w-12 shrink-0 border border-[var(--border)] object-cover"
                                  />
                                )}
                                <div className="min-w-0">
                                  <div className="font-semibold text-[var(--fg)]">
                                    {row.title}
                                  </div>
                                  <div className="mt-0.5 flex items-center gap-2 text-[11px] text-[var(--muted)]">
                                    <span>{CATEGORY_LABELS[row.category]}</span>
                                    <span>·</span>
                                    <a
                                      href={row.avito_url}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="font-medium text-[var(--accent)] underline-offset-2 hover:underline"
                                    >
                                      Открыть Avito ↗
                                    </a>
                                  </div>
                                </div>
                              </div>
                            </td>

                            <td className="font-mono-num px-3 py-3 text-right align-top font-semibold">
                              {fmtRub(row.russia_price_rub)}
                            </td>

                            <td className="max-w-xs px-4 py-3 align-top">
                              {row.china_url ||
                              row.best_1688_url ||
                              row.best_taobao_url ? (
                                <div className="flex items-start gap-2.5">
                                  {row.china_image && (
                                    <img
                                      src={row.china_image}
                                      alt={row.china_title || "Китай"}
                                      className="h-12 w-12 shrink-0 border border-[var(--border)] object-cover"
                                    />
                                  )}
                                  <div className="min-w-0 space-y-1">
                                    {row.china_title && (
                                      <div className="line-clamp-2 text-[var(--fg)]">
                                        {row.china_title}
                                      </div>
                                    )}
                                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                                      {row.best_1688_url && (
                                        <a
                                          href={row.best_1688_url}
                                          target="_blank"
                                          rel="noreferrer"
                                          className="border border-[var(--border)] bg-[var(--surface-alt)] px-1.5 py-0.5 font-semibold text-[var(--accent)] hover:underline"
                                        >
                                          1688: {row.best_1688_price_cny} ¥ ↗
                                        </a>
                                      )}
                                      {row.best_taobao_url && (
                                        <a
                                          href={row.best_taobao_url}
                                          target="_blank"
                                          rel="noreferrer"
                                          className="border border-[var(--border)] bg-[var(--surface-alt)] px-1.5 py-0.5 font-semibold text-[var(--accent)] hover:underline"
                                        >
                                          Taobao: {row.best_taobao_price_cny} ¥ ↗
                                        </a>
                                      )}
                                      <span className="text-[var(--muted)]">
                                        ({row.china_offers_count})
                                      </span>
                                    </div>
                                  </div>
                                </div>
                              ) : (
                                <span className="text-[var(--muted)]">
                                  Не искали
                                </span>
                              )}
                            </td>

                            <td className="font-mono-num px-3 py-3 text-right align-top">
                              {row.china_price_cny
                                ? `${row.china_price_cny} ¥`
                                : "—"}
                            </td>

                            <td className="font-mono-num px-3 py-3 text-right align-top">
                              {fmtRub(row.china_cost_rub)}
                            </td>

                            <td className="font-mono-num px-3 py-3 text-right align-top font-semibold">
                              {fmtRub(row.gross_spread_rub)}
                            </td>

                            <td className="font-mono-num px-3 py-3 text-right align-top">
                              {row.net_profit_rub ? (
                                <span
                                  className={`font-semibold ${
                                    marginNum !== null && marginNum >= 25
                                      ? "text-[var(--ok)]"
                                      : "text-[var(--accent)]"
                                  }`}
                                >
                                  {fmtRub(row.net_profit_rub)} ({row.margin_percent}%)
                                </span>
                              ) : (
                                "—"
                              )}
                            </td>

                            <td className="px-4 py-3 text-right align-top">
                              <div className="inline-flex items-center gap-1.5">
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() =>
                                    void handleAnalyzeProduct(row.product_id)
                                  }
                                  className="border border-[var(--fg)] bg-[var(--fg)] px-2.5 py-1 text-[11px] font-semibold text-white hover:opacity-90 disabled:opacity-40"
                                >
                                  {row.china_offers_count > 0
                                    ? "Пересчитать"
                                    : "Найти в Китае"}
                                </button>
                                <button
                                  type="button"
                                  disabled={busy}
                                  title="Удалить позицию"
                                  onClick={() =>
                                    void handleDeleteProduct(row.product_id)
                                  }
                                  className="border border-[var(--border)] bg-[var(--surface)] px-2 py-1 text-[11px] font-semibold text-[var(--muted)] hover:border-[var(--accent)] hover:text-[var(--accent)]"
                                >
                                  ×
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            {/* Launch Form */}
            <section className="border border-[var(--border)] bg-[var(--surface)] p-5">
              <h2 className="mb-4 text-sm font-bold uppercase tracking-wider">
                Новый поиск товаров (Aside Browser)
              </h2>
              <form
                onSubmit={handleCreateJob}
                className="grid gap-4 md:grid-cols-5"
              >
                <div>
                  <label className="mb-1 block text-[11px] font-semibold uppercase text-[var(--muted)]">
                    Категория
                  </label>
                  <select
                    value={category}
                    onChange={(e) =>
                      setCategory(e.target.value as ProductCategory)
                    }
                    className="w-full border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-xs"
                  >
                    {(
                      ["shoes", "clothing", "accessories", "theme"] as ProductCategory[]
                    ).map((cat) => {
                      const rule = categories.find((c) => c.category === cat);
                      return (
                        <option key={cat} value={cat}>
                          {CATEGORY_LABELS[cat]}
                          {rule ? ` (мин. ${rule.min_margin_percent}%)` : ""}
                        </option>
                      );
                    })}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] font-semibold uppercase text-[var(--muted)]">
                    Тематика
                  </label>
                  <input
                    type="text"
                    value={theme}
                    onChange={(e) => setTheme(e.target.value)}
                    placeholder="бег, трейл, gorpcore"
                    className="w-full border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-xs"
                  />
                </div>

                <div className="md:col-span-2">
                  <label className="mb-1 block text-[11px] font-semibold uppercase text-[var(--muted)]">
                    Ключевые слова
                  </label>
                  <input
                    type="text"
                    value={keywordsText}
                    onChange={(e) => setKeywordsText(e.target.value)}
                    placeholder="майка Nike Aeroswift, шорты Nike"
                    className="w-full border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-xs"
                  />
                </div>

                <div className="flex items-end gap-2">
                  <select
                    value={target}
                    onChange={(e) =>
                      setTarget(e.target.value as "avito" | "1688" | "taobao")
                    }
                    className="border border-[var(--border)] bg-[var(--surface)] px-2.5 py-2 text-xs"
                  >
                    <option value="avito">Avito</option>
                    <option value="1688">1688</option>
                    <option value="taobao">Taobao</option>
                  </select>
                  <select
                    value={priority}
                    onChange={(e) => setPriority(Number(e.target.value))}
                    className="border border-[var(--border)] bg-[var(--surface)] px-2 py-2 text-xs"
                  >
                    <option value={0}>P0</option>
                    <option value={10}>P1</option>
                    <option value={20}>P2</option>
                    <option value={30}>P3</option>
                  </select>
                  <button
                    type="submit"
                    disabled={busy || emergencyStop}
                    className="flex-1 bg-[var(--accent)] px-4 py-2 text-xs font-semibold uppercase tracking-wider text-white hover:opacity-90 disabled:opacity-40"
                  >
                    Запуск
                  </button>
                </div>
              </form>
            </section>
          </>
        )}

        {tab === "discovery" && (
          <section className="border border-[var(--border)] bg-[var(--surface)]">
            <div className="border-b border-[var(--border)] bg-[var(--surface-alt)] px-4 py-3 text-sm font-bold uppercase tracking-wider">
              Товары на Avito ({products.length})
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border)] bg-[var(--surface-alt)] text-[11px] uppercase tracking-wider text-[var(--muted)]">
                    <th className="px-4 py-2.5">Название</th>
                    <th className="px-3 py-2.5">Категория</th>
                    <th className="px-3 py-2.5 text-right">Цена РФ</th>
                    <th className="px-3 py-2.5">Статус</th>
                    <th className="px-4 py-2.5 text-right">Действие</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {products.map((p) => (
                    <tr key={p.id} className="hover:bg-[var(--surface-alt)]/50">
                      <td className="px-4 py-2.5">
                        <div className="font-semibold">{p.title}</div>
                        <a
                          href={p.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[11px] text-[var(--accent)] hover:underline"
                        >
                          Avito ↗
                        </a>
                      </td>
                      <td className="px-3 py-2.5">{CATEGORY_LABELS[p.category]}</td>
                      <td className="font-mono-num px-3 py-2.5 text-right font-semibold">
                        {fmtRub(p.reference_price)}
                      </td>
                      <td className="font-mono-num px-3 py-2.5 text-[11px]">
                        {p.status}
                      </td>
                      <td className="px-4 py-2.5 text-right">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleAnalyzeProduct(p.id)}
                          className="border border-[var(--fg)] bg-[var(--fg)] px-2.5 py-1 text-[11px] font-semibold text-white hover:opacity-90"
                        >
                          Китай + Анализ
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {tab === "sourcing" && (
          <section className="border border-[var(--border)] bg-[var(--surface)]">
            <div className="border-b border-[var(--border)] bg-[var(--surface-alt)] px-4 py-3 text-sm font-bold uppercase tracking-wider">
              Предложения из Китая: 1688 / Taobao ({sourcing.length})
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border)] bg-[var(--surface-alt)] text-[11px] uppercase tracking-wider text-[var(--muted)]">
                    <th className="px-4 py-2.5">Площадка</th>
                    <th className="px-4 py-2.5">Лот</th>
                    <th className="px-3 py-2.5 text-right">Цена CNY</th>
                    <th className="px-3 py-2.5 text-right">Себестоимость (13×+4×+20)</th>
                    <th className="px-3 py-2.5 text-right">MOQ</th>
                    <th className="px-4 py-2.5 text-right">Ссылка</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {sourcing.map((s) => {
                    const cny = Number(s.price);
                    const costRub = (17 * cny + 20).toFixed(2);
                    return (
                      <tr key={s.id} className="hover:bg-[var(--surface-alt)]/50">
                        <td className="px-4 py-2.5 font-semibold uppercase">
                          {s.platform}
                        </td>
                        <td className="max-w-md px-4 py-2.5">{s.title}</td>
                        <td className="font-mono-num px-3 py-2.5 text-right font-semibold">
                          {s.price} {s.currency}
                        </td>
                        <td className="font-mono-num px-3 py-2.5 text-right">
                          {fmtRub(costRub)}
                        </td>
                        <td className="font-mono-num px-3 py-2.5 text-right">
                          {s.moq}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <a
                            href={s.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="font-medium text-[var(--accent)] hover:underline"
                          >
                            Открыть ↗
                          </a>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {tab === "economics" && (
          <section className="grid gap-6 lg:grid-cols-2">
            <div className="border border-[var(--border)] bg-[var(--surface)] p-5">
              <h2 className="mb-1 text-sm font-bold uppercase tracking-wider">
                Калькулятор себестоимости и маржи (Decimal)
              </h2>
              <p className="mb-4 text-xs text-[var(--muted)]">
                Формула BrickRunner: себестоимость = 13 × CNY + 4 × CNY + 20 ₽
              </p>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <label className="space-y-1">
                  <span className="font-semibold uppercase text-[var(--muted)]">
                    Цена Китай (CNY)
                  </span>
                  <input
                    type="number"
                    value={priceCny}
                    onChange={(e) => {
                      const v = Number(e.target.value);
                      setPriceCny(v);
                      setChinaLogistics(0);
                      setIntlLogistics(4 * v + 20);
                    }}
                    className="font-mono-num w-full border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-sm"
                  />
                </label>
                <label className="space-y-1">
                  <span className="font-semibold uppercase text-[var(--muted)]">
                    Курс (база 13)
                  </span>
                  <input
                    type="number"
                    step="0.1"
                    value={exchangeRate}
                    onChange={(e) => setExchangeRate(Number(e.target.value))}
                    className="font-mono-num w-full border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-sm"
                  />
                </label>
                <label className="space-y-1">
                  <span className="font-semibold uppercase text-[var(--muted)]">
                    Цена продажи РФ (RUB)
                  </span>
                  <input
                    type="number"
                    value={sellingPrice}
                    onChange={(e) => setSellingPrice(Number(e.target.value))}
                    className="font-mono-num w-full border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-sm"
                  />
                </label>
                <label className="space-y-1">
                  <span className="font-semibold uppercase text-[var(--muted)]">
                    Доставка (4×CNY+20)
                  </span>
                  <input
                    type="number"
                    value={chinaLogistics + intlLogistics}
                    onChange={(e) => {
                      setChinaLogistics(0);
                      setIntlLogistics(Number(e.target.value));
                    }}
                    className="font-mono-num w-full border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-sm"
                  />
                </label>
              </div>
              <button
                type="button"
                onClick={() => void runEconomicsSim()}
                className="mt-4 w-full bg-[var(--fg)] py-2.5 text-xs font-semibold uppercase tracking-wider text-white hover:opacity-90"
              >
                Рассчитать
              </button>
            </div>

            <div className="border border-[var(--border)] bg-[var(--surface)] p-5">
              <h2 className="mb-4 text-sm font-bold uppercase tracking-wider">
                Сценарии курса и маржинальность
              </h2>
              {econResult && (
                <div className="space-y-4 text-xs">
                  <div className="grid grid-cols-3 border border-[var(--border)]">
                    <div className="p-3">
                      <div className="text-[var(--muted)]">Себестоимость</div>
                      <div className="font-mono-num mt-1 text-base font-bold">
                        {fmtRub(econResult.total_cost_rub)}
                      </div>
                    </div>
                    <div className="border-l border-[var(--border)] p-3">
                      <div className="text-[var(--muted)]">Чистая прибыль</div>
                      <div className="font-mono-num mt-1 text-base font-bold text-[var(--ok)]">
                        {fmtRub(econResult.net_profit_rub)}
                      </div>
                    </div>
                    <div className="border-l border-[var(--border)] p-3">
                      <div className="text-[var(--muted)]">Маржа</div>
                      <div className="font-mono-num mt-1 text-base font-bold">
                        {econResult.margin_percent}%
                      </div>
                    </div>
                  </div>
                  <div className="text-[var(--muted)]">
                    Минимальная цена продажи под маржу 25%:{" "}
                    <strong className="font-mono-num text-[var(--fg)]">
                      {fmtRub(econResult.min_selling_price_rub)}
                    </strong>
                  </div>
                  <table className="w-full border-collapse border border-[var(--border)]">
                    <thead>
                      <tr className="border-b border-[var(--border)] bg-[var(--surface-alt)] text-[11px] uppercase text-[var(--muted)]">
                        <th className="px-3 py-1.5 text-left">Сдвиг курса</th>
                        <th className="px-3 py-1.5 text-right">Себестоимость</th>
                        <th className="px-3 py-1.5 text-right">Прибыль</th>
                        <th className="px-3 py-1.5 text-right">Маржа</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)] font-mono-num">
                      {econResult.scenarios.map((sc) => (
                        <tr key={sc.rate_shift_percent}>
                          <td className="px-3 py-1.5">
                            {sc.exchange_rate} ({sc.rate_shift_percent}%)
                          </td>
                          <td className="px-3 py-1.5 text-right">
                            {fmtRub(sc.total_cost_rub)}
                          </td>
                          <td className="px-3 py-1.5 text-right">
                            {fmtRub(sc.net_profit_rub)}
                          </td>
                          <td className="px-3 py-1.5 text-right">
                            {sc.margin_percent}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        )}

        {tab === "publishing" && (
          <section className="border border-[var(--border)] bg-[var(--surface)]">
            <div className="border-b border-[var(--border)] bg-[var(--surface-alt)] px-4 py-3 text-sm font-bold uppercase tracking-wider">
              Публикации (Dry Run & Live)
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border)] bg-[var(--surface-alt)] text-[11px] uppercase text-[var(--muted)]">
                    <th className="px-4 py-2.5">Черновик</th>
                    <th className="px-3 py-2.5 text-right">Цена</th>
                    <th className="px-3 py-2.5">Проверка</th>
                    <th className="px-4 py-2.5 text-right">Действие</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {publishing.drafts.length === 0 ? (
                    <tr>
                      <td
                        colSpan={4}
                        className="px-4 py-8 text-center text-[var(--muted)]"
                      >
                        Готовых черновиков пока нет.
                      </td>
                    </tr>
                  ) : (
                    publishing.drafts.map((d) => (
                      <tr key={d.id}>
                        <td className="px-4 py-2.5 font-semibold">{d.title}</td>
                        <td className="font-mono-num px-3 py-2.5 text-right">
                          {d.price} {d.currency}
                        </td>
                        <td className="font-mono-num px-3 py-2.5">
                          {d.validation_status}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <button
                            type="button"
                            disabled={busy || d.validation_status !== "READY"}
                            onClick={() =>
                              void handleDryRunPublish(d.market_product_id)
                            }
                            className="bg-[var(--fg)] px-3 py-1 text-[11px] font-semibold text-white disabled:opacity-40"
                          >
                            Dry Run Publish
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {tab === "monitor" && (
          <section className="border border-[var(--border)] bg-[var(--surface)]">
            <div className="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface-alt)] px-4 py-3">
              <h2 className="text-sm font-bold uppercase tracking-wider">
                Журнал агентов (Aside Browser)
              </h2>
              <span className="text-xs text-[var(--muted)]">
                1 активная сессия · обновление 5с
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border)] bg-[var(--surface-alt)] text-[11px] uppercase text-[var(--muted)]">
                    <th className="px-4 py-2.5">Статус</th>
                    <th className="px-3 py-2.5">Площадка / Категория</th>
                    <th className="px-3 py-2.5">Ключи</th>
                    <th className="px-3 py-2.5">Приоритет</th>
                    <th className="px-4 py-2.5 text-right">Время</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {jobs.map((job) => {
                    const cat = job.config.input?.category;
                    return (
                      <tr key={job.id} className="align-top">
                        <td className="font-mono-num px-4 py-2.5 font-semibold">
                          {job.status}
                        </td>
                        <td className="px-3 py-2.5">
                          <span className="font-semibold uppercase">
                            {job.config.target || "avito"}
                          </span>{" "}
                          · {cat ? CATEGORY_LABELS[cat] : job.job_type}
                          {job.error && (
                            <div className="mt-1 text-[11px] text-[var(--accent)]">
                              {job.error}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-[var(--muted)]">
                          {job.config.input?.keywords?.join(", ") || "—"}
                        </td>
                        <td className="font-mono-num px-3 py-2.5">
                          P{Math.floor(job.priority / 10)}
                        </td>
                        <td className="font-mono-num px-4 py-2.5 text-right text-[var(--muted)]">
                          {new Date(job.created_at).toLocaleTimeString("ru-RU")}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
