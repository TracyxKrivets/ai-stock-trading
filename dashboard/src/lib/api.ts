import type {
  PaperStatus, RiskStatus, BacktestSummary, BacktestDetail,
  BacktestRunResult, AIProvider, AIResearchRecord,
} from './types';

const BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

async function req<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    cache: 'no-store',
    ...options,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

// Paper trading
export const getPaperStatus = () => req<PaperStatus>('/paper/status');
export const startPaper = () => req<{ message: string }>('/paper/start', { method: 'POST' });
export const stopPaper = () => req<{ message: string }>('/paper/stop', { method: 'POST' });
export const submitOrder = (body: object) =>
  req<{ order_id: number; status: string }>('/paper/order', { method: 'POST', body: JSON.stringify(body) });
export const closePosition = (symbol: string, price: number) =>
  req<{ message: string }>(`/paper/close/${symbol}?current_price=${price}`, { method: 'POST' });
export const runStrategies = (symbols: string[], market: string) =>
  req<{ results: unknown[] }>('/paper/run-strategies', { method: 'POST', body: JSON.stringify({ symbols, market }) });

// Risk
export const getRiskStatus = () => req<RiskStatus>('/risk');
export const triggerEmergencyStop = (reason: string) =>
  req<{ message: string }>('/risk/emergency-stop', { method: 'POST', body: JSON.stringify({ reason }) });
export const resetEmergencyStop = () =>
  req<{ message: string }>('/risk/emergency-stop/reset', { method: 'POST' });

// Backtests
export const listBacktests = () => req<{ count: number; records: BacktestSummary[] }>('/backtests');
export const runBacktest = (body: object) => req<BacktestRunResult>('/backtests/run', { method: 'POST', body: JSON.stringify(body) });
export const getBacktest = (id: number) => req<BacktestDetail>(`/backtests/${id}`);

// AI Research
export const getAIProviders = () => req<{ providers: AIProvider[]; note: string }>('/ai/providers');
export const analyzeMarket = (body: object) =>
  req<{ provider: string | null; symbol: string; result: string; research_id: number | null; prompt_tokens: number; completion_tokens: number }>('/ai/analyze', { method: 'POST', body: JSON.stringify(body) });
export const summarizeNews = (body: object) =>
  req<{ provider: string | null; symbol: string; result: string; research_id: number | null; news_count: number }>('/ai/summarize-news', { method: 'POST', body: JSON.stringify(body) });
export const evaluateStrategy = (body: object) =>
  req<{ provider: string | null; strategy_type: string; result: string; research_id: number | null }>('/ai/evaluate-strategy', { method: 'POST', body: JSON.stringify(body) });
export const listResearch = () =>
  req<{ count: number; records: AIResearchRecord[] }>('/ai/research');
