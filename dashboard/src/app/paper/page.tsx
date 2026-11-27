'use client';
import useSWR from 'swr';
import { useState } from 'react';
import { getPaperStatus, startPaper, stopPaper, submitOrder, closePosition, runStrategies } from '@/lib/api';
import type { Position } from '@/lib/types';

export default function PaperTradingPage() {
  const { data: paper, mutate } = useSWR('paper-status-pt', getPaperStatus, { refreshInterval: 5000 });

  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);

  // Order form state
  const [symbol, setSymbol] = useState('');
  const [side, setSide] = useState<'buy' | 'sell'>('buy');
  const [quantity, setQuantity] = useState('');
  const [strategy, setStrategy] = useState('manual');
  const [market, setMarket] = useState('KR');

  // Close form state
  const [closeSymbol, setCloseSymbol] = useState('');
  const [closePrice, setClosePrice] = useState('');

  // Run strategies state
  const [watchlist, setWatchlist] = useState('005930,000660,035420');
  const [stratMarket, setStratMarket] = useState('KR');

  async function run<T>(fn: () => Promise<T>, successMsg?: string) {
    setBusy(true);
    setMsg(null);
    try {
      const r = await fn() as { message?: string };
      setMsg({ text: successMsg ?? r?.message ?? 'Done', ok: true });
      await mutate();
    } catch (e) {
      setMsg({ text: String(e), ok: false });
    } finally {
      setBusy(false);
    }
  }

  const portfolio = paper?.portfolio;
  const cash = portfolio ? parseFloat(portfolio.cash_balance) : 0;

  return (
    <div className="p-6 max-w-5xl">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-bold text-white">Paper Trading</h1>
          <p className="text-sm text-gray-400 mt-0.5">Simulated orders — no real money</p>
        </div>
        <div className="flex items-center gap-2">
          <span className={`text-xs px-2.5 py-1 rounded-full border font-medium ${
            paper?.is_running
              ? 'bg-green-500/15 text-green-400 border-green-500/30'
              : 'bg-gray-800 text-gray-500 border-gray-700'
          }`}>
            {paper?.is_running ? '● Running' : '● Stopped'}
          </span>
          {!paper?.is_running ? (
            <button
              onClick={() => run(startPaper)}
              disabled={busy}
              className="px-3 py-1.5 bg-green-600 hover:bg-green-500 text-white text-sm rounded-lg disabled:opacity-50"
            >
              Start
            </button>
          ) : (
            <button
              onClick={() => run(stopPaper)}
              disabled={busy}
              className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 text-white text-sm rounded-lg disabled:opacity-50"
            >
              Stop
            </button>
          )}
        </div>
      </div>

      {/* Portfolio summary */}
      {portfolio && (
        <div className="grid grid-cols-3 gap-3 mb-6">
          {[
            ['Cash', `₩${cash.toLocaleString()}`],
            ['Total Value', `₩${parseFloat(portfolio.total_value).toLocaleString()}`],
            ['Positions', String(paper?.positions?.length ?? 0)],
          ].map(([label, val]) => (
            <div key={label} className="bg-gray-900 border border-gray-800 rounded-xl p-4">
              <p className="text-xs text-gray-500 mb-1">{label}</p>
              <p className="text-base font-bold text-white">{val}</p>
            </div>
          ))}
        </div>
      )}

      {msg && (
        <div className={`mb-4 px-4 py-2.5 rounded-lg text-sm border ${
          msg.ok
            ? 'bg-green-500/10 text-green-400 border-green-500/20'
            : 'bg-red-500/10 text-red-400 border-red-500/20'
        }`}>
          {msg.text}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mb-6">
        {/* Place Order */}
        <div className="lg:col-span-1 bg-gray-900 border border-gray-800 rounded-xl p-4">
          <h2 className="text-sm font-medium text-gray-300 mb-4">Place Order</h2>
          <div className="space-y-3">
            <Field label="Symbol">
              <input
                value={symbol}
                onChange={e => setSymbol(e.target.value.toUpperCase())}
                placeholder="e.g. 005930"
                className="input"
              />
            </Field>
            <Field label="Side">
              <select value={side} onChange={e => setSide(e.target.value as 'buy' | 'sell')} className="input">
                <option value="buy">Buy</option>
                <option value="sell">Sell</option>
              </select>
            </Field>
            <Field label="Quantity">
              <input
                type="number"
                min="1"
                value={quantity}
                onChange={e => setQuantity(e.target.value)}
                placeholder="e.g. 10"
                className="input"
              />
            </Field>
            <Field label="Strategy">
              <select value={strategy} onChange={e => setStrategy(e.target.value)} className="input">
                <option value="manual">Manual</option>
                <option value="day">Day Trading</option>
                <option value="swing">Swing</option>
                <option value="longterm">Long-term</option>
              </select>
            </Field>
            <Field label="Market">
              <select value={market} onChange={e => setMarket(e.target.value)} className="input">
                <option value="KR">KR</option>
                <option value="US">US</option>
              </select>
            </Field>
            <button
              disabled={busy || !symbol || !quantity}
              onClick={() => run(() => submitOrder({
                symbol, side, quantity: parseInt(quantity),
                strategy_type: strategy, market,
                order_type: 'market', current_price: 0, skip_market_hours: true,
              }), 'Order submitted')}
              className="w-full py-2 bg-blue-600 hover:bg-blue-500 text-white text-sm rounded-lg disabled:opacity-50 font-medium"
            >
              {side === 'buy' ? 'Buy' : 'Sell'} {symbol || '—'}
            </button>
          </div>
        </div>

        {/* Close Position + Run Strategies */}
        <div className="lg:col-span-2 space-y-4">
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
            <h2 className="text-sm font-medium text-gray-300 mb-4">Close Position</h2>
            <div className="flex gap-2">
              <input
                value={closeSymbol}
                onChange={e => setCloseSymbol(e.target.value.toUpperCase())}
                placeholder="Symbol"
                className="input flex-1"
              />
              <input
                type="number"
                value={closePrice}
                onChange={e => setClosePrice(e.target.value)}
                placeholder="Current price"
                className="input flex-1"
              />
              <button
                disabled={busy || !closeSymbol || !closePrice}
                onClick={() => run(
                  () => closePosition(closeSymbol, parseFloat(closePrice)),
                  'Position closed',
                )}
                className="px-4 py-2 bg-red-600 hover:bg-red-500 text-white text-sm rounded-lg disabled:opacity-50 font-medium shrink-0"
              >
                Close
              </button>
            </div>
          </div>

          <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
            <h2 className="text-sm font-medium text-gray-300 mb-1">Run Strategies</h2>
            <p className="text-xs text-gray-500 mb-3">
              Analyses each symbol with all three strategies and auto-submits actionable signals.
            </p>
            <div className="flex gap-2 mb-2">
              <input
                value={watchlist}
                onChange={e => setWatchlist(e.target.value)}
                placeholder="005930,000660,AAPL"
                className="input flex-1"
              />
              <select value={stratMarket} onChange={e => setStratMarket(e.target.value)} className="input w-20">
                <option value="KR">KR</option>
                <option value="US">US</option>
              </select>
            </div>
            <button
              disabled={busy || !paper?.is_running}
              onClick={() => run(
                () => runStrategies(watchlist.split(',').map(s => s.trim()).filter(Boolean), stratMarket),
                'Strategies executed',
              )}
              className="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white text-sm rounded-lg disabled:opacity-50 font-medium"
            >
              {paper?.is_running ? 'Run Strategies' : 'Start engine first'}
            </button>
          </div>
        </div>
      </div>

      {/* Positions */}
      <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
        <h2 className="text-sm font-medium text-gray-300 mb-3">
          Open Positions{paper?.positions?.length ? ` (${paper.positions.length})` : ''}
        </h2>
        {!paper?.positions?.length ? (
          <p className="text-gray-600 text-sm py-4 text-center">No open positions</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-gray-800">
                <Th>Symbol</Th><Th>Market</Th><Th>Strategy</Th><Th>Qty</Th>
                <Th>Avg Entry</Th><Th>Unrealised P&L</Th><th className="pb-2"></th>
              </tr>
            </thead>
            <tbody>
              {paper.positions.map((p: Position) => (
                <tr key={p.id} className="border-b border-gray-800/50">
                  <Td><span className="font-medium text-white">{p.symbol}</span></Td>
                  <Td><span className="text-gray-400">{p.market}</span></Td>
                  <Td><span className="text-gray-400">{p.strategy_type}</span></Td>
                  <Td>{p.quantity}</Td>
                  <Td>₩{parseFloat(p.avg_entry_price).toLocaleString()}</Td>
                  <Td>
                    <span className={parseFloat(p.unrealized_pnl ?? '0') >= 0 ? 'text-green-400' : 'text-red-400'}>
                      ₩{parseFloat(p.unrealized_pnl ?? '0').toLocaleString()}
                    </span>
                  </Td>
                  <Td>
                    <button
                      onClick={() => {
                        const price = p.current_price ?? p.avg_entry_price;
                        run(() => closePosition(p.symbol, parseFloat(price)), `Closed ${p.symbol}`);
                      }}
                      className="text-xs text-red-400 hover:text-red-300 px-2 py-1 rounded border border-red-500/30 hover:border-red-500/60"
                    >
                      Close
                    </button>
                  </Td>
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
function Th({ children }: { children: React.ReactNode }) {
  return <th className="text-left pb-2 pr-3 font-medium">{children}</th>;
}
function Td({ children }: { children: React.ReactNode }) {
  return <td className="py-2 pr-3">{children}</td>;
}
