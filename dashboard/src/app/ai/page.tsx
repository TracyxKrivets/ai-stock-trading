'use client';
import useSWR from 'swr';
import { useState } from 'react';
import { getAIProviders, analyzeMarket, summarizeNews, evaluateStrategy, listResearch } from '@/lib/api';
import type { AIProvider, AIResearchRecord } from '@/lib/types';

type Tab = 'analyze' | 'news' | 'strategy';

export default function AIResearchPage() {
  const { data: providers } = useSWR('ai-providers', getAIProviders, { refreshInterval: 10000 });
  const { data: history, mutate: mutateHistory } = useSWR('ai-research-list', listResearch);

  const [tab, setTab] = useState<Tab>('analyze');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ text: string; provider: string | null; tokens: number } | null>(null);
  const [err, setErr] = useState('');

  // Analyze form
  const [aSymbol, setASymbol] = useState('AAPL');
  const [aMarket, setAMarket] = useState('US');
  const [aPrice, setAPrice] = useState('');
  const [aChange, setAChange] = useState('');

  // News form
  const [nSymbol, setNSymbol] = useState('AAPL');
  const [nNews, setNNews] = useState('Apple reports record quarterly revenue\nNew iPhone model boosts sales by 20%\nWarren Buffett increases Apple stake');

  // Strategy form
  const [sType, setSType] = useState('swing');
  const [sReturn, setSReturn] = useState('12.5');
  const [sWinRate, setSWinRate] = useState('0.58');
  const [sPF, setSPF] = useState('1.7');
  const [sDrawdown, setSDrawdown] = useState('7.2');
  const [sSharpe, setSSharpe] = useState('1.1');
  const [sTrades, setSTrades] = useState('32');

  async function run(fn: () => Promise<{ result: string; provider: string | null; prompt_tokens?: number; completion_tokens?: number }>) {
    setBusy(true);
    setErr('');
    setResult(null);
    try {
      const r = await fn();
      setResult({
        text: r.result,
        provider: r.provider,
        tokens: (r.prompt_tokens ?? 0) + (r.completion_tokens ?? 0),
      });
      await mutateHistory();
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  }

  function runAnalyze() {
    return run(() => analyzeMarket({
      symbol: aSymbol.toUpperCase(),
      market: aMarket,
      context: {
        ...(aPrice ? { current_price: parseFloat(aPrice) } : {}),
        ...(aChange ? { daily_change_pct: parseFloat(aChange) } : {}),
        signals: [],
      },
    }));
  }

  function runNews() {
    const items = nNews.split('\n').map(s => s.trim()).filter(Boolean);
    return run(() => summarizeNews({ symbol: nSymbol.toUpperCase(), news_items: items }));
  }

  function runStrategy() {
    return run(() => evaluateStrategy({
      strategy_type: sType,
      performance_data: {
        total_return_pct: parseFloat(sReturn),
        win_rate: parseFloat(sWinRate),
        profit_factor: parseFloat(sPF),
        max_drawdown_pct: parseFloat(sDrawdown),
        sharpe_ratio: parseFloat(sSharpe),
        n_trades: parseInt(sTrades),
      },
    }));
  }

  const hasProvider = providers?.providers?.some((p: AIProvider) => p.is_available);

  return (
    <div className="p-6 max-w-5xl">
      <div className="mb-6">
        <h1 className="text-xl font-bold text-white">AI Research</h1>
        <p className="text-sm text-gray-400 mt-0.5">Advisory analysis only — cannot place orders</p>
      </div>

      {/* Provider status */}
      <div className="grid grid-cols-3 gap-3 mb-6">
        {(providers?.providers ?? []).map((p: AIProvider) => (
          <div key={p.name} className={`bg-gray-900 border rounded-xl p-3 ${
            p.is_available ? 'border-gray-800' : 'border-gray-800/50 opacity-60'
          }`}>
            <div className="flex items-center justify-between mb-1">
              <span className="text-sm font-medium text-gray-300 capitalize">{p.name}</span>
              <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${
                p.is_available
                  ? 'bg-green-500/20 text-green-400'
                  : 'bg-gray-700 text-gray-500'
              }`}>
                {p.is_available ? 'Ready' : 'No key'}
              </span>
            </div>
            <p className="text-xs text-gray-600">{p.model}</p>
            {p.is_default && <p className="text-[10px] text-blue-400 mt-0.5">default</p>}
          </div>
        ))}
      </div>

      {!hasProvider && (
        <div className="bg-yellow-500/10 border border-yellow-500/30 rounded-xl p-3 text-yellow-400 text-sm mb-6">
          No AI provider configured. Add ANTHROPIC_API_KEY, OPENAI_API_KEY, or GEMINI_API_KEY to your .env file.
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4 mb-6">
        {/* Input panel */}
        <div className="lg:col-span-2 bg-gray-900 border border-gray-800 rounded-xl p-4">
          {/* Tabs */}
          <div className="flex gap-1 mb-4 bg-gray-800 p-1 rounded-lg">
            {(['analyze', 'news', 'strategy'] as Tab[]).map(t => (
              <button
                key={t}
                onClick={() => { setTab(t); setResult(null); setErr(''); }}
                className={`flex-1 text-xs py-1.5 rounded-md font-medium transition-colors ${
                  tab === t ? 'bg-blue-600 text-white' : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                {t === 'analyze' ? 'Market' : t === 'news' ? 'News' : 'Strategy'}
              </button>
            ))}
          </div>

          {tab === 'analyze' && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-2">
                <Field label="Symbol">
                  <input value={aSymbol} onChange={e => setASymbol(e.target.value)} className="input" />
                </Field>
                <Field label="Market">
                  <select value={aMarket} onChange={e => setAMarket(e.target.value)} className="input">
                    <option value="US">US</option>
                    <option value="KR">KR</option>
                  </select>
                </Field>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Current Price">
                  <input type="number" value={aPrice} onChange={e => setAPrice(e.target.value)} placeholder="optional" className="input" />
                </Field>
                <Field label="Daily Change %">
                  <input type="number" value={aChange} onChange={e => setAChange(e.target.value)} placeholder="optional" className="input" />
                </Field>
              </div>
              <button onClick={runAnalyze} disabled={busy} className="btn-primary w-full">
                {busy ? 'Analysing…' : 'Analyse Market'}
              </button>
            </div>
          )}

          {tab === 'news' && (
            <div className="space-y-3">
              <Field label="Symbol">
                <input value={nSymbol} onChange={e => setNSymbol(e.target.value)} className="input" />
              </Field>
              <Field label="Headlines (one per line)">
                <textarea
                  value={nNews}
                  onChange={e => setNNews(e.target.value)}
                  rows={6}
                  className="input resize-y text-sm"
                />
              </Field>
              <button onClick={runNews} disabled={busy} className="btn-primary w-full">
                {busy ? 'Summarising…' : 'Summarise News'}
              </button>
            </div>
          )}

          {tab === 'strategy' && (
            <div className="space-y-3">
              <Field label="Strategy Type">
                <select value={sType} onChange={e => setSType(e.target.value)} className="input">
                  <option value="day">Day Trading</option>
                  <option value="swing">Swing</option>
                  <option value="longterm">Long-term</option>
                </select>
              </Field>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Return %"><input type="number" value={sReturn} onChange={e => setSReturn(e.target.value)} className="input" /></Field>
                <Field label="Win Rate"><input type="number" step="0.01" value={sWinRate} onChange={e => setSWinRate(e.target.value)} className="input" /></Field>
                <Field label="Profit Factor"><input type="number" step="0.1" value={sPF} onChange={e => setSPF(e.target.value)} className="input" /></Field>
                <Field label="Max Drawdown %"><input type="number" step="0.1" value={sDrawdown} onChange={e => setSDrawdown(e.target.value)} className="input" /></Field>
                <Field label="Sharpe Ratio"><input type="number" step="0.1" value={sSharpe} onChange={e => setSSharpe(e.target.value)} className="input" /></Field>
                <Field label="# Trades"><input type="number" value={sTrades} onChange={e => setSTrades(e.target.value)} className="input" /></Field>
              </div>
              <button onClick={runStrategy} disabled={busy} className="btn-primary w-full">
                {busy ? 'Evaluating…' : 'Evaluate Strategy'}
              </button>
            </div>
          )}
        </div>

        {/* Result panel */}
        <div className="lg:col-span-3 bg-gray-900 border border-gray-800 rounded-xl p-4 flex flex-col">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-medium text-gray-300">Result</h2>
            {result?.provider && (
              <span className="text-xs text-gray-500">
                {result.provider} · {result.tokens} tokens
              </span>
            )}
          </div>
          {err && (
            <div className="bg-red-500/10 border border-red-500/20 rounded-lg p-3 text-red-400 text-sm mb-3">{err}</div>
          )}
          {result ? (
            <div className="flex-1 overflow-y-auto">
              <p className="text-sm text-gray-200 whitespace-pre-wrap leading-relaxed">{result.text}</p>
            </div>
          ) : (
            <div className="flex-1 flex items-center justify-center">
              <p className="text-gray-600 text-sm">
                {busy ? 'Waiting for AI response…' : 'Run an analysis to see results.'}
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Research history */}
      <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
        <h2 className="text-sm font-medium text-gray-300 mb-3">
          Recent Research{history?.count ? ` (${history.count})` : ''}
        </h2>
        {!history?.records?.length ? (
          <p className="text-gray-600 text-sm py-4 text-center">No research history yet</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-gray-800">
                <th className="text-left pb-2 pr-3">Type</th>
                <th className="text-left pb-2 pr-3">Subject</th>
                <th className="text-left pb-2 pr-3">Provider</th>
                <th className="text-left pb-2 pr-3">Tokens</th>
                <th className="text-left pb-2 pr-3">Preview</th>
                <th className="text-left pb-2">Time</th>
              </tr>
            </thead>
            <tbody>
              {history.records.map((r: AIResearchRecord) => (
                <tr key={r.id} className="border-b border-gray-800/50">
                  <td className="py-2 pr-3 text-gray-400">{r.research_type.replace('_', ' ')}</td>
                  <td className="py-2 pr-3 font-medium text-white">{r.subject}</td>
                  <td className="py-2 pr-3 text-gray-500">{r.provider}</td>
                  <td className="py-2 pr-3 text-gray-500">{r.prompt_tokens + r.completion_tokens}</td>
                  <td className="py-2 pr-3 text-gray-500 max-w-xs truncate">{r.result_preview}</td>
                  <td className="py-2 text-gray-600">{new Date(r.created_at).toLocaleTimeString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <label className="text-xs text-gray-500 mb-1 block">{label}</label>
      {children}
    </div>
  );
}
