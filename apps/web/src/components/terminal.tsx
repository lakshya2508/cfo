"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  Bell,
  ChevronDown,
  CircleHelp,
  Command,
  FileText,
  LayoutDashboard,
  LoaderCircle,
  MessageSquareText,
  Plus,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  WalletCards,
} from "lucide-react";
import { z } from "zod";
import { MarketChart, type Candle } from "@/components/market-chart";

const PriceSchema = z.object({
  instrument: z.object({ symbol: z.string(), exchange: z.string(), name: z.string(), data_mode: z.string() }),
  price: z.union([z.string(), z.number()]),
  previous_close: z.union([z.string(), z.number()]),
  change: z.union([z.string(), z.number()]),
  change_percent: z.union([z.string(), z.number()]),
  volume: z.number(),
  provenance: z.object({ source: z.string(), observed_at: z.string(), freshness: z.string() }),
});
const CandleSchema = z.object({ timestamp: z.string(), open: z.union([z.string(), z.number()]), high: z.union([z.string(), z.number()]), low: z.union([z.string(), z.number()]), close: z.union([z.string(), z.number()]), volume: z.number() });
const OHLCVSchema = z.object({ candles: z.array(CandleSchema), provenance: z.object({ source: z.string(), observed_at: z.string(), freshness: z.string() }) });
const AnalyticsSchema = z.object({
  trend: z.object({ sma_20: z.number().nullable(), ema_20: z.number().nullable(), sma_50: z.number().nullable() }),
  momentum: z.object({ rsi_14: z.number().nullable(), macd: z.object({ histogram: z.number().nullable() }) }),
  volume: z.object({ ratio_to_average_20: z.number().nullable() }),
  returns: z.object({ daily_percent: z.number().nullable(), weekly_percent: z.number().nullable(), monthly_percent: z.number().nullable() }),
  provenance: z.object({ source: z.string(), observed_at: z.string(), freshness: z.string() }),
});
const QuerySchema = z.object({
  status: z.string(), message: z.string(), intent: z.string(),
  evidence: z.array(z.object({ id: z.string(), title: z.string(), source: z.object({ name: z.string(), url: z.string().nullable() }), timestamp: z.string(), freshness: z.string(), model_eligible: z.boolean(), exclusion_reason: z.string().nullable() })),
  research: z.object({ status: z.string(), limitation: z.string().nullable(), news: z.array(z.unknown()), filings: z.array(z.unknown()), sectors: z.array(z.unknown()) }).nullable().optional(),
  trace: z.object({ request_id: z.string(), latency_ms: z.number(), final_status: z.string(), tools_called: z.array(z.object({ name: z.string(), status: z.string(), latency_ms: z.number() })), errors: z.array(z.string()) }),
  analysis: z.object({ summary: z.string() }).nullable().optional(),
});
const SessionSchema = z.object({ authenticated: z.boolean(), user_id: z.string().optional(), scopes: z.array(z.string()).optional() });

type Price = z.infer<typeof PriceSchema>;
type Analytics = z.infer<typeof AnalyticsSchema>;
type QueryResult = z.infer<typeof QuerySchema>;

async function getJson<T>(path: string, schema: z.ZodType<T>): Promise<T> {
  const response = await fetch(`/api/backend/${path}`, { cache: "no-store" });
  if (!response.ok) throw new Error(response.status === 404 ? "Symbol not found" : "Market data is unavailable");
  return schema.parse(await response.json());
}

function formatPrice(value: string | number | null | undefined) {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  return `₹${Number(value).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatMetric(value: number | null | undefined, suffix = "") {
  return value == null ? "—" : `${value.toFixed(2)}${suffix}`;
}

const watchlist = [
  { symbol: "RELIANCE", name: "Reliance Industries", tint: "violet" },
  { symbol: "TCS", name: "Tata Consultancy Services", tint: "blue" },
  { symbol: "HDFCBANK", name: "HDFC Bank", tint: "green" },
  { symbol: "INFY", name: "Infosys", tint: "orange" },
  { symbol: "SBIN", name: "State Bank of India", tint: "pink" },
];

export function Terminal({ initialSymbol }: { initialSymbol: string }) {
  const router = useRouter();
  const [symbol, setSymbol] = useState(initialSymbol);
  const [search, setSearch] = useState(initialSymbol);
  const [prompt, setPrompt] = useState("");
  const [range, setRange] = useState("3M");
  const [query, setQuery] = useState<QueryResult | null>(null);
  const [queryError, setQueryError] = useState("");
  const [asking, setAsking] = useState(false);
  const [session, setSession] = useState<{ status: "checking" | "signed-in" | "signed-out" | "unavailable"; userId?: string; scopes: string[] }>({ status: "checking", scopes: [] });
  const [loginUsername, setLoginUsername] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginError, setLoginError] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const instrument = watchlist.find((item) => item.symbol === symbol) ?? { symbol, name: symbol, tint: "blue" };
  const priceQuery = useQuery({ queryKey: ["price", symbol], queryFn: () => getJson(`/market/${encodeURIComponent(symbol)}/price`, PriceSchema) });
  const candleLimits: Record<string, number> = { "1M": 21, "3M": 63, "6M": 126, "1Y": 250 };
  const candleLimit = candleLimits[range] ?? 63;
  const ohlcvQuery = useQuery({ queryKey: ["ohlcv", symbol, candleLimit], queryFn: () => getJson(`/market/${encodeURIComponent(symbol)}/ohlcv?limit=${candleLimit}`, OHLCVSchema) });
  const analyticsQuery = useQuery({ queryKey: ["analytics", symbol], queryFn: () => getJson(`/market/${encodeURIComponent(symbol)}/analytics?limit=250`, AnalyticsSchema) });
  const price: Price | undefined = priceQuery.data;
  const analytics: Analytics | undefined = analyticsQuery.data;
  const candles = useMemo(() => ohlcvQuery.data?.candles ?? [], [ohlcvQuery.data]) as Candle[];
  const loading = priceQuery.isLoading || ohlcvQuery.isLoading || analyticsQuery.isLoading;
  const apiError = priceQuery.error?.message ?? ohlcvQuery.error?.message ?? analyticsQuery.error?.message;

  useEffect(() => {
    fetch("/api/session", { cache: "no-store" }).then(async (response) => {
      const result = SessionSchema.safeParse(await response.json());
      if (response.status === 503) setSession({ status: "unavailable", scopes: [] });
      else if (result.success && result.data.authenticated) setSession({ status: "signed-in", userId: result.data.user_id, scopes: result.data.scopes ?? [] });
      else setSession({ status: "signed-out", scopes: [] });
    }).catch(() => setSession({ status: "unavailable", scopes: [] }));
  }, []);

  function openSymbol(event: FormEvent) {
    event.preventDefault();
    const cleaned = search.trim().toUpperCase().replace(/^NSE:/, "").replace(/^BSE:/, "");
    if (!cleaned) return;
    setSymbol(cleaned);
    setSearch(cleaned);
    setQuery(null);
    router.push(`/stocks/${encodeURIComponent(cleaned)}`);
  }

  async function askQuestion(event: FormEvent) {
    event.preventDefault();
    const question = prompt.trim();
    if (!question) return;
    setAsking(true);
    setQueryError("");
    try {
      const response = await fetch("/api/backend/analysis/query", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ query: question, conversation_id: "terminal-session" }),
      });
      if (response.status === 401) {
        setSession({ status: "signed-out", scopes: [] });
        throw new Error("Your sign-in expired. Sign in again to continue.");
      }
      const parsed = QuerySchema.safeParse(await response.json());
      if (!response.ok || !parsed.success) throw new Error("Analysis service is unavailable or returned an invalid response.");
      setQuery(parsed.data);
    } catch (error) {
      setQueryError(error instanceof Error ? error.message : "Unable to reach the analysis service.");
    } finally {
      setAsking(false);
    }
  }

  async function signIn(event: FormEvent) {
    event.preventDefault();
    setLoginBusy(true);
    setLoginError("");
    try {
      const response = await fetch("/api/session", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ username: loginUsername.trim(), password: loginPassword }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail ?? "Sign-in failed.");
      const current = await fetch("/api/session", { cache: "no-store" });
      const parsed = SessionSchema.safeParse(await current.json());
      if (!parsed.success || !parsed.data.authenticated) throw new Error("Sign-in could not be confirmed.");
      setSession({ status: "signed-in", userId: parsed.data.user_id, scopes: parsed.data.scopes ?? [] });
      setLoginPassword("");
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : "Unable to sign in.");
    } finally {
      setLoginBusy(false);
    }
  }

  async function signOut() {
    await fetch("/api/session", { method: "DELETE" }).catch(() => undefined);
    setSession({ status: "signed-out", scopes: [] });
    setQuery(null);
  }

  const gain = Number(price?.change_percent ?? 0) >= 0;
  const timeLabel = price ? new Date(price.provenance.observed_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Waiting for provider";
  const today = new Date().toLocaleDateString("en-IN", { weekday: "long", month: "long", day: "2-digit", year: "numeric" }).toUpperCase();

  return (
    <div className="terminal-shell">
      <aside className="sidebar">
        <Link className="brand" href="/" aria-label="ai.finance home"><span className="brand-mark"><Activity size={19} strokeWidth={2.5} /></span><span>ai<span className="brand-dot">.</span>finance</span></Link>
        <div className="workspace-picker"><div className="workspace-icon">A</div><div><strong>Atlas Capital</strong><small>Personal workspace</small></div><ChevronDown size={15} /></div>
        <div className="nav-caption">WORKSPACE</div>
        <nav className="main-nav">
          <Link className="nav-link active" href="/"><LayoutDashboard size={17} />Overview</Link>
          <a className="nav-link" href="#market"><BarChart3 size={17} />Markets<span className="nav-pill">5</span></a>
          <a className="nav-link" href="#assistant"><MessageSquareText size={17} />AI Analyst</a>
          <a className="nav-link" href="#evidence"><FileText size={17} />Research</a>
          <a className="nav-link" href="#watchlist"><WalletCards size={17} />Watchlist</a>
        </nav>
        <div className="watchlist-head"><span className="nav-caption">WATCHLIST</span><button aria-label="Add to watchlist" className="icon-button"><Plus size={15} /></button></div>
        <div className="watchlist-items" id="watchlist">
          {watchlist.map((item) => (
            <button key={item.symbol} className={`watch-item ${symbol === item.symbol ? "selected" : ""}`} onClick={() => { setSymbol(item.symbol); setSearch(item.symbol); router.push(`/stocks/${item.symbol}`); }}>
              <span className={`ticker-icon ${item.tint}`}>{item.symbol.slice(0, 1)}</span><span className="watch-name"><strong>{item.symbol}</strong><small>{item.name}</small></span><span className="watch-price">{symbol === item.symbol && price ? formatPrice(price.price) : "···"}</span>
            </button>
          ))}
        </div>
        <div className="sidebar-bottom"><a className="nav-link" href="#help"><CircleHelp size={17} />Help center</a><a className="nav-link" href="#settings"><Settings2 size={17} />Settings</a><div className="profile"><div className="avatar">{session.userId?.slice(0, 2).toUpperCase() ?? "AF"}</div><div><strong>{session.userId ?? "Guest session"}</strong><small>{session.status === "signed-in" ? "Authenticated" : "Read-only access"}</small></div>{session.status === "signed-in" && <button className="signout-button" onClick={() => void signOut()}>Sign out</button>}</div></div>
      </aside>

      <main className="main-content">
        <header className="topbar"><div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>Overview</strong></div><div className="top-actions"><div className="api-status"><span className={`status-dot ${apiError ? "offline" : ""}`} />{apiError ? "API offline" : "Market feed"}</div>{session.status === "signed-in" && <button className="top-signout" onClick={() => void signOut()}>Sign out</button>}<button className="icon-button notification" aria-label="Notifications"><Bell size={18} /><i /></button><div className="top-avatar">{session.userId?.slice(0, 2).toUpperCase() ?? "AF"}</div></div></header>
        <div className="page-wrap">
          <section className="welcome-row"><div><div className="eyebrow">{today} <span className="eyebrow-line" /></div><h1>Good afternoon, Arjun <span className="wave">✳</span></h1><p className="subtitle">Your markets, in focus. Here’s what’s happening today.</p></div><form className="search-box" onSubmit={openSymbol}><Search size={17} /><input value={search} onChange={(event) => setSearch(event.target.value)} aria-label="Search a stock symbol" placeholder="Search a symbol or company" /><kbd><Command size={11} /> K</kbd></form></section>

          {apiError && <div className="connection-alert"><span className="alert-icon"><Activity size={17} /></span><div><strong>Market data unavailable</strong><p>{apiError}. Check the symbol and API service.</p></div><button onClick={() => { void priceQuery.refetch(); void ohlcvQuery.refetch(); void analyticsQuery.refetch(); }}>Retry</button></div>}

          {price?.instrument.data_mode === "simulated" && <div className="simulation-alert"><span className="simulation-icon">SIM</span><div><strong>Simulated development data</strong><p>These fixture prices and candles are not live market data and must not be used for trading decisions.</p></div></div>}

          <section className="market-banner"><div className="banner-left"><span className="live-ring" /><div><strong>Market overview</strong><span>NSE <b>·</b> Exchange session feed not connected <b>·</b> Refresh to request current provider data</span></div></div><div className="banner-right"><span className="banner-label">NIFTY 50</span><strong>—</strong><span className="neutral-change">Index feed not connected</span></div><div className="banner-right second-index"><span className="banner-label">SENSEX</span><strong>—</strong><span className="neutral-change">Index feed not connected</span></div></section>

          <section className="section-heading" id="market"><div><h2>{instrument.name}</h2><p>{symbol} <span>·</span> NSE <span>·</span> Equity</p></div><div className="range-control">{Object.keys(candleLimits).map((period) => <button key={period} className={range === period ? "range-active" : ""} onClick={() => setRange(period)}>{period}</button>)}</div></section>

          <section className="quote-grid">
            <div className="quote-primary"><span className="metric-label">LAST TRADED PRICE</span><div className="price-line">{loading ? <span className="skeleton price-skeleton" /> : formatPrice(price?.price)}{price && <span className={`change-chip ${gain ? "up" : "down"}`}>{gain ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}{Math.abs(Number(price.change_percent)).toFixed(2)}%</span>}</div><div className="quote-foot">Prev. close <strong>{formatPrice(price?.previous_close)}</strong><span className="foot-divider" />Updated {timeLabel}</div></div>
            <MetricCard label="DAY CHANGE" value={price ? `${gain ? "+" : "−"}${formatPrice(Math.abs(Number(price.change)))}` : "—"} sub={price ? `${Number(price.change_percent).toFixed(2)}% today` : "Awaiting quote"} color={gain ? "positive" : "negative"} />
            <MetricCard label="VOLUME" value={price ? Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 2 }).format(price.volume) : "—"} sub="Shares traded" />
            <MetricCard label="RSI · 14" value={formatMetric(analytics?.momentum.rsi_14)} sub="Momentum indicator" />
            <MetricCard label="20D VOLUME RATIO" value={formatMetric(analytics?.volume.ratio_to_average_20, "×")} sub="vs. recent average" />
          </section>

          <section className="content-grid">
            <div className="panel chart-panel"><div className="panel-head"><div><h3>Price performance</h3><p>Daily close · {range} view ({candles.length} sessions)</p></div><span className="chart-unit">INR</span></div><div className="chart-summary"><strong>{formatPrice(price?.price)}</strong>{price && <span className={gain ? "text-positive" : "text-negative"}>{gain ? "+" : "−"}{formatPrice(Math.abs(Number(price.change)))} ({Number(price.change_percent).toFixed(2)}%)</span>}</div><MarketChart candles={candles} /><div className="chart-legend"><span><i className="legend-dot" />Closing price</span><span>Source: {price?.provenance.source ?? "—"}</span></div></div>

            <section className="panel assistant-panel" id="assistant"><div className="assistant-title"><div className="sparkle-icon"><Sparkles size={17} /></div><div><h3>Ask ai.finance</h3><p>Grounded in market evidence</p></div><span className="beta-tag">BETA</span></div>{session.status === "signed-in" && session.scopes.includes("analysis:query") ? <><div className="assistant-context"><span className="context-symbol">{symbol}</span><span>Context added to your question</span></div><div className="suggestion-list"><button onClick={() => setPrompt(`Why is ${symbol} moving today?`)}>Why is {symbol} moving today?<ArrowUpRight size={14} /></button><button onClick={() => setPrompt(`Show technical indicators for ${symbol}`)}>Show technical indicators<ArrowUpRight size={14} /></button><button onClick={() => setPrompt(`Show recent verified news for ${symbol}`)}>What’s the latest verified news?<ArrowUpRight size={14} /></button></div><form className="ask-form" onSubmit={askQuestion}><textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="Ask about a stock, trend, or market…" rows={2} aria-label="Ask the financial analyst" /><div className="ask-controls"><span><ShieldCheck size={13} /> Authenticated · evidence-first</span><button type="submit" disabled={asking || !prompt.trim()} aria-label="Submit question">{asking ? <LoaderCircle size={16} className="spin" /> : <ArrowUpRight size={17} />}</button></div></form>{queryError && <p className="query-error">{queryError}</p>}{query && <QueryAnswer result={query} />}</> : session.status === "checking" ? <div className="login-state">Checking secure session…</div> : session.status === "unavailable" ? <div className="login-state login-warning">Authentication service is unavailable. Analysis access is paused.</div> : <form className="login-form" onSubmit={signIn}><div className="login-copy"><strong>Sign in to run analysis</strong><p>Read-only market data remains public. Use your configured account for protected AI analysis.</p></div><label>Username<input autoComplete="username" value={loginUsername} onChange={(event) => setLoginUsername(event.target.value)} required /></label><label>Password<input autoComplete="current-password" type="password" value={loginPassword} onChange={(event) => setLoginPassword(event.target.value)} required minLength={12} /></label><button type="submit" disabled={loginBusy || !loginUsername || !loginPassword}>{loginBusy ? <LoaderCircle size={15} className="spin" /> : "Sign in securely"}</button>{loginError && <small className="login-error">{loginError}</small>}</form>}</section>
          </section>

          <section className="bottom-grid"><div className="panel indicators-panel"><div className="panel-head"><div><h3>Technical snapshot</h3><p>Calculated from daily OHLCV data</p></div><Link href={`/stocks/${symbol}`} className="view-link">View stock <ArrowUpRight size={14} /></Link></div><div className="indicator-list"><Indicator label="20-day SMA" value={formatPrice(analytics?.trend.sma_20)} /><Indicator label="20-day EMA" value={formatPrice(analytics?.trend.ema_20)} /><Indicator label="50-day SMA" value={formatPrice(analytics?.trend.sma_50)} /><Indicator label="MACD histogram" value={formatMetric(analytics?.momentum.macd.histogram)} /><Indicator label="1-week return" value={formatMetric(analytics?.returns.weekly_percent, "%")} /></div><div className="panel-note"><ShieldCheck size={14} /> Technical metrics are calculated by the API. They are not forecasts.</div></div>
            <div className="panel evidence-panel" id="evidence"><div className="panel-head"><div><h3>Research &amp; evidence</h3><p>Verified sources linked to your analysis</p></div><span className="unavailable-tag"><span />Provider offline</span></div><div className="research-empty"><div className="empty-icon"><FileText size={19} /></div><div><strong>No verified research feed connected</strong><p>News, filings, and sector context will appear here when an authorized provider is configured.</p></div></div>{query?.evidence?.length ? <div className="evidence-items">{query.evidence.map((item) => <div className="evidence-item" key={item.id}><div><strong>{item.title}</strong><small>{item.source.name} · {new Date(item.timestamp).toLocaleString("en-IN")}</small></div><span className={item.model_eligible ? "eligible-pill" : "excluded-pill"}>{item.freshness}</span>{item.source.url && <a href={item.source.url} target="_blank" rel="noreferrer">Source</a>}</div>)}</div> : null}</div></section>

          <footer className="disclaimer"><ShieldCheck size={15} /><span>ai.finance provides analytical and educational market insights. It is not a SEBI-registered Investment Adviser and does not provide personalized investment advice.</span><span className="disclaimer-version">v0.1</span></footer>
        </div>
      </main>
    </div>
  );
}

function MetricCard({ label, value, sub, color = "" }: { label: string; value: string; sub: string; color?: string }) {
  return <div className="metric-card"><span className="metric-label">{label}</span><strong className={color}>{value}</strong><small>{sub}</small></div>;
}

function Indicator({ label, value }: { label: string; value: string }) {
  return <div className="indicator-row"><span>{label}</span><strong>{value}</strong></div>;
}

function QueryAnswer({ result }: { result: QueryResult }) {
  return <div className="query-answer"><div className={`answer-status ${result.status}`}>{result.status === "unavailable" ? "Evidence unavailable" : result.status}</div><p>{result.analysis?.summary ?? result.message}</p>{result.research?.limitation && <small>{result.research.limitation}</small>}<details><summary>Execution trace · {result.trace.latency_ms.toFixed(0)} ms</summary><div className="trace-list">{result.trace.tools_called.map((tool, index) => <div key={`${tool.name}-${index}`}><span>{tool.name}</span><small>{tool.status} · {tool.latency_ms.toFixed(0)} ms</small></div>)}</div>{result.trace.errors.length > 0 && <small>Provider notes: {result.trace.errors.join(", ")}</small>}<code>{result.trace.request_id}</code></details></div>;
}
