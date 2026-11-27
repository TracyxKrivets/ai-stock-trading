'use client';
import useSWR from 'swr';
import { useState } from 'react';
import { listBacktests, runBacktest } from '@/lib/api';
import type { BacktestRunResult, BacktestSummary } from '@/lib/types';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts';

function generateCandles(n = 300, startPrice = 50000) {
  const candles = [];
  let price = startPrice;
  let date = new Date('2024-01-02');
  let count = 0;
  while (count < n) {
    const dow = date.getDay();
    if (dow !== 0 && dow !== 6) {
      // Every 20 bars create a dip to bring RSI down
      const isDip = count % 20 === 0 && count > 0;
      const pctChange = isDip ? -(Math.random() * 0.025 + 0.015) : (Math.random() * 0.02 - 0.007);
      const open = price;
      price = Math.max(price * (1 + pctChange), startPrice * 0.3);
      candles.push({
        timestamp: date.toISOString().slice(0, 19),
        open: Math.round(open),
        high: Math.round(Math.max(open, price) * (1 + Math.random() * 0.004)),
        low: Math.round(Math.min(open, price) * (1 - Math.random() * 0.004)),
        close: Math.round(price),
        volume: Math.floor(Math.random() * 500000 + 50000),
      });
      count++;
    }
    date = new Date(date.getTime() + 86400000);
  }
  return candles;
}

export default function BacktestsPage() {
  const { data: list, mutate } = useSWR('backtests-list', listBacktests);

  // Form
  const [stratType, setStratType] = useState('swing');
  const [symbol, setSymbol] = useState('005930');
  const [bMarket, setBMarket] = useState('KR');
  const [capital, setCapital] = useState('1000000');
  const [commission, setCommission] = useState('0.015');
  const [candleJson, setCandleJson] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<BacktestRunResult | null>(null);
  const [err, setErr] = useState('');

  function fillSample() {
    const candles = generateCandles(300);
    setCandleJson(JSON.stringify(candles, null, 2));
  }

  async function handleRun() {
    setBusy(true);
    setErr('');
    setResult(null);
    try {
      let candles: unknown[];
      try {
        candles = JSON.parse(candleJson);
      } catch {
        throw new Error('Invalid candle JSON — check format.');
      }
      const r = await runBacktest({
        strategy_type: stratType,
        symbol: symbol.toUpperCase(),
        market: bMarket,
        initial_capital: parseFloat(capital),
        commission_pct: parseFloat(commission) / 100,
        candles,
      });
      setResult(r);
      await mutate();
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  }

  const chartData = result?.equity_curve?.map((v, i) => ({ bar: i, value: Math.round(v) })) ?? [];
  const returnPositive = result ? result.total_return_pct >= 0 : false;

  return (
    <div className="p-6 max-w-6xl">
      <div className="mb-6">
        <h1 className="text-xl font-bold text-white">Backtests</h1>
        <p className="text-sm text-gray-400 mt-0.5">Bar-by-bar strategy simulation with no look-ahead</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4 mb-6">
        {/* Form */}
        <div className="lg:col-span-2 bg-gray-900 border border-gray-800 rounded-xl p-4">
          <h2 className="text-sm font-medium text-gray-300 mb-4">Run Backtest</h2>
          <div className="space-y-3">
            <Field label="Strategy">
              <select value={stratType} onChange={e => setStratType(e.target.value)} className="input">
                <option value="day">Day Trading (≥51 candles)</option>
                <option value="swing">Swing (≥221 candles)</option>
                <option value="longterm">Long-term (≥251 candles)</option>
              </select>
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Symbol">
                <input value={symbol} onChange={e => setSymbol(e.target.value)} className="input" />
              </Field>
              <Field label="Market">
                <select value={bMarket} onChange={e => setBMarket(e.target.value)} className="input">
                  <option value="KR">KR</option>
                  <option value="US">US</option>
                </select>
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Capital (₩)">
                <input type="number" value={capital} onChange={e => setCapital(e.target.value)} className="input" />
              </Field>
              <Field label="Commission (%)">
                <input type="number" step="0.001" value={commission} onChange={e => setCommission(e.target.value)} className="input" />
              </Field>
            </div>
            <Field label="Candle data (JSON)">
              <div className="flex gap-1 mb-1">
                <button
                  onClick={fillSample}
                  className="text-xs text-blue-400 hover:text-blue-300 px-2 py-1 border border-blue-500/30 rounded"
                >
                  Generate sample (300 bars)
                </button>
              </div>
              <textarea
                value={candleJson}
                onChange={e => setCandleJson(e.target.value)}
                rows={5}
                placeholder={'[\n  {"timestamp":"2024-01-02T09:00:00","open":50000,"high":50200,"low":49800,"close":50100,"volume":100000},\n  …\n]'}
                className="input font-mono text-[11px] resize-y"
              />
            </Field>
            {err && <p className="text-xs text-red-400">{err}</p>}
            <button
              onClick={handleRun}
              disabled={busy || !candleJson}
              className="w-full py-2 bg-blue-600 hover:bg-blue-500 text-white text-sm rounded-lg disabled:opacity-50 font-medium"
            >
              {busy ? 'Running…' : 'Run Backtest'}
            </button>
          </div>
        </div>

        {/* Results */}
        <div className="lg:col-span-3 space-y-4">
          {result ? (
            <>
              <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                <div className="flex items-center justify-between mb-3">
                  <h2 className="text-sm font-medium text-gray-300">
                    {result.symbol} · {result.strategy_name}
                  </h2>
                  <span className={`text-sm font-bold ${returnPositive ? 'text-green-400' : 'text-red-400'}`}>
                    {returnPositive ? '+' : ''}{result.total_return_pct.toFixed(2)}%
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-3 mb-4">
                  {[
                    ['Trades', String(result.n_trades)],
                    ['Win Rate', `${(result.win_rate * 100).toFixed(1)}%`],
                    ['Profit Factor', result.profit_factor === 999 ? '∞' : result.profit_factor.toFixed(2)],
                    ['Max Drawdown', `-${result.max_drawdown_pct.toFixed(2)}%`],
                    ['Sharpe', result.sharpe_ratio.toFixed(2)],
                    ['Sortino', result.sortino_ratio.toFixed(2)],
                  ].map(([k, v]) => (
                    <div key={k} className="bg-gray-800/50 rounded-lg p-2.5">
                      <p className="text-[11px] text-gray-500 mb-0.5">{k}</p>
                      <p className="text-sm font-bold text-white">{v}</p>
                    </div>
                  ))}
                </div>
                {chartData.length > 0 && (
                  <ResponsiveContainer width="100%" height={160}>
                    <LineChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                      <XAxis dataKey="bar" stroke="#4b5563" tick={{ fontSize: 10 }} />
                      <YAxis stroke="#4b5563" tick={{ fontSize: 10 }} width={70} tickFormatter={v => `₩${(v/1000).toFixed(0)}k`} />
                      <Tooltip
                        contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151', borderRadius: '8px', fontSize: 11 }}
                        formatter={(v) => [`₩${Number(v ?? 0).toLocaleString()}`, 'Equity']}
                      />
                      <Line type="monotone" dataKey="value" stroke={returnPositive ? '#22c55e' : '#ef4444'} dot={false} strokeWidth={1.5} />
                    </LineChart>
                  </ResponsiveContainer>
                )}
              </div>

              {result.trades.length > 0 && (
                <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                  <h3 className="text-sm font-medium text-gray-300 mb-3">Trades ({result.trades.length})</h3>
                  <div className="max-h-48 overflow-y-auto">
                    <table className="w-full text-xs">
                      <thead className="sticky top-0 bg-gray-900">
                        <tr className="text-gray-500 border-b border-gray-800">
                          <th className="text-left pb-2 pr-3">#</th>
                          <th className="text-left pb-2 pr-3">Entry</th>
                          <th className="text-left pb-2 pr-3">Exit</th>
                          <th className="text-left pb-2 pr-3">P&L</th>
                          <th className="text-left pb-2">Exit</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.trades.map((t, i) => (
                          <tr key={i} className="border-b border-gray-800/50">
                            <td className="py-1.5 pr-3 text-gray-500">{i + 1}</td>
                            <td className="py-1.5 pr-3">₩{parseFloat(t.entry_price).toLocaleString()}</td>
                            <td className="py-1.5 pr-3">₩{parseFloat(t.exit_price).toLocaleString()}</td>
                            <td className={`py-1.5 pr-3 font-medium ${parseFloat(t.pnl) >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                              {t.pnl_pct >= 0 ? '+' : ''}{t.pnl_pct.toFixed(2)}%
                            </td>
                            <td className="py-1.5 text-gray-500">{t.exit_reason}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-8 text-center">
              <p className="text-gray-600 text-sm">Run a backtest to see results here.</p>
              <p className="text-gray-700 text-xs mt-1">Use &#34;Generate sample&#34; to fill in test candles.</p>
            </div>
          )}
        </div>
      </div>

      {/* History */}
      <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
        <h2 className="text-sm font-medium text-gray-300 mb-3">
          Recent Backtests{list?.count ? ` (${list.count})` : ''}
        </h2>
        {!list?.records?.length ? (
          <p className="text-gray-600 text-sm py-4 text-center">No backtest history yet</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-gray-800">
                <th className="text-left pb-2 pr-3">Symbol</th>
                <th className="text-left pb-2 pr-3">Strategy</th>
                <th className="text-left pb-2 pr-3">Return</th>
                <th className="text-left pb-2 pr-3">Trades</th>
                <th className="text-left pb-2 pr-3">Win Rate</th>
                <th className="text-left pb-2">Date</th>
              </tr>
            </thead>
            <tbody>
              {list.records.map((b: BacktestSummary) => (
                <tr key={b.id} className="border-b border-gray-800/50">
                  <td className="py-2 pr-3 font-medium text-white">{b.symbol}</td>
                  <td className="py-2 pr-3 text-gray-400">{b.strategy_name}</td>
                  <td className={`py-2 pr-3 font-medium ${b.total_return_pct >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                    {b.total_return_pct >= 0 ? '+' : ''}{b.total_return_pct.toFixed(2)}%
                  </td>
                  <td className="py-2 pr-3 text-gray-400">{b.n_trades}</td>
                  <td className="py-2 pr-3 text-gray-400">{(b.win_rate * 100).toFixed(1)}%</td>
                  <td className="py-2 text-gray-600">{new Date(b.created_at).toLocaleDateString()}</td>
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
