'use client';
import useSWR from 'swr';
import { useState } from 'react';
import { getPaperStatus, getRiskStatus, startPaper, stopPaper, triggerEmergencyStop } from '@/lib/api';
import type { Position, Order } from '@/lib/types';

function fmt(val: string | number | undefined, prefix = '₩') {
  if (val === undefined || val === null) return '—';
  const n = typeof val === 'string' ? parseFloat(val) : val;
  return `${prefix}${n.toLocaleString()}`;
}

function PnlCell({ value }: { value: string }) {
  const n = parseFloat(value);
  const cls = n > 0 ? 'text-green-400' : n < 0 ? 'text-red-400' : 'text-gray-400';
  return <span className={cls}>{fmt(value)}</span>;
}

function StatCard({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="bg-gray-900 rounded-xl border border-gray-800 p-4">
      <p className="text-xs text-gray-500 mb-1">{label}</p>
      <div className="text-lg font-bold text-white">{children}</div>
    </div>
  );
}

export default function OverviewPage() {
  const { data: paper, mutate: mutatePaper, error: paperErr } = useSWR(
    'paper-status', getPaperStatus, { refreshInterval: 5000 },
  );
  const { data: risk, mutate: mutateRisk } = useSWR(
    'risk-status', getRiskStatus, { refreshInterval: 5000 },
  );
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  async function action(fn: () => Promise<unknown>) {
    setBusy(true);
    setMsg('');
    try {
      const r = await fn() as { message?: string };
      setMsg(r?.message ?? '');
    } catch (e) {
      setMsg(String(e));
    } finally {
      setBusy(false);
      await mutatePaper();
      await mutateRisk();
    }
  }

  const portfolio = paper?.portfolio;
  const totalValue = portfolio ? parseFloat(portfolio.total_value) : 0;
  const cash = portfolio ? parseFloat(portfolio.cash_balance) : 0;
  const dailyPnl = portfolio ? parseFloat(portfolio.daily_pnl) : 0;
  const weeklyPnl = portfolio ? parseFloat(portfolio.weekly_pnl) : 0;

  if (paperErr) {
    return (
      <div className="p-6">
        <div className="bg-red-500/10 border border-red-500/30 rounded-xl p-4 text-red-400 text-sm">
          Cannot connect to backend at localhost:8000. Start the API server first.
        </div>
      </div>
    );
  }

  return (
    <div className="p-6 max-w-6xl">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-bold text-white">Overview</h1>
          <p className="text-sm text-gray-400 mt-0.5">Paper trading dashboard — no real money</p>
        </div>
        <div className="flex items-center gap-2">
          {risk?.emergency_stop && (
            <span className="bg-red-500/15 text-red-400 text-xs px-2.5 py-1 rounded-full border border-red-500/30 font-medium">
              ⛔ Emergency Stop Active
            </span>
          )}
          <span className={`text-xs px-2.5 py-1 rounded-full border font-medium ${
            paper?.is_running
              ? 'bg-green-500/15 text-green-400 border-green-500/30'
              : 'bg-gray-800 text-gray-500 border-gray-700'
          }`}>
            {paper?.is_running ? '● Running' : '● Stopped'}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-5">
        <StatCard label="Portfolio Value">{fmt(totalValue)}</StatCard>
        <StatCard label="Cash Available">{fmt(cash)}</StatCard>
        <StatCard label="Daily P&L"><PnlCell value={String(dailyPnl)} /></StatCard>
        <StatCard label="Weekly P&L"><PnlCell value={String(weeklyPnl)} /></StatCard>
      </div>

      <div className="flex flex-wrap gap-2 mb-6">
        {!paper?.is_running ? (
          <button
            onClick={() => action(startPaper)}
            disabled={busy}
            className="px-4 py-2 bg-green-600 hover:bg-green-500 text-white text-sm rounded-lg font-medium disabled:opacity-50 transition-colors"
          >
            Start Engine
          </button>
        ) : (
          <button
            onClick={() => action(stopPaper)}
            disabled={busy}
            className="px-4 py-2 bg-gray-700 hover:bg-gray-600 text-white text-sm rounded-lg font-medium disabled:opacity-50 transition-colors"
          >
            Stop Engine
          </button>
        )}
        {!risk?.emergency_stop ? (
          <button
            onClick={() => action(() => triggerEmergencyStop('Manual dashboard trigger'))}
            disabled={busy}
            className="px-4 py-2 bg-red-700/40 hover:bg-red-700/70 text-red-300 text-sm rounded-lg border border-red-700/50 font-medium transition-colors"
          >
            Emergency Stop
          </button>
        ) : (
          <span className="text-xs text-red-400 self-center">
            Emergency stop active — go to Risk page to reset.
          </span>
        )}
        {msg && <span className="text-xs text-gray-400 self-center">{msg}</span>}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Section title="Open Positions" count={paper?.positions?.length}>
          {!paper?.positions?.length ? (
            <Empty>No open positions</Empty>
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-500 border-b border-gray-800">
                  <Th>Symbol</Th><Th>Qty</Th><Th>Avg Entry</Th><Th>Unrealised P&L</Th>
                </tr>
              </thead>
              <tbody>
                {paper.positions.map((p: Position) => (
                  <tr key={p.id} className="border-b border-gray-800/50">
                    <Td>
                      <span className="font-medium text-white">{p.symbol}</span>
                      <span className="text-gray-600 ml-1 text-[10px]">{p.market}</span>
                    </Td>
                    <Td>{p.quantity}</Td>
                    <Td>{fmt(p.avg_entry_price)}</Td>
                    <Td><PnlCell value={p.unrealized_pnl ?? '0'} /></Td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Section>

        <Section title="Recent Orders" count={paper?.recent_orders?.length}>
          {!paper?.recent_orders?.length ? (
            <Empty>No orders yet</Empty>
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-500 border-b border-gray-800">
                  <Th>Symbol</Th><Th>Side</Th><Th>Qty</Th><Th>Status</Th><Th>Time</Th>
                </tr>
              </thead>
              <tbody>
                {paper.recent_orders.map((o: Order) => (
                  <tr key={o.id} className="border-b border-gray-800/50">
                    <Td><span className="font-medium text-white">{o.symbol}</span></Td>
                    <Td>
                      <span className={o.side === 'buy' ? 'text-green-400' : 'text-red-400'}>
                        {o.side.toUpperCase()}
                      </span>
                    </Td>
                    <Td>{o.quantity}</Td>
                    <Td>
                      <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                        o.status === 'filled' ? 'bg-green-500/20 text-green-400' :
                        o.status === 'rejected' ? 'bg-red-500/20 text-red-400' :
                        'bg-gray-700 text-gray-400'
                      }`}>{o.status}</span>
                    </Td>
                    <Td className="text-gray-500">{new Date(o.created_at).toLocaleTimeString()}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Section>
      </div>
    </div>
  );
}

function Section({ title, count, children }: { title: string; count?: number; children: React.ReactNode }) {
  return (
    <div className="bg-gray-900 rounded-xl border border-gray-800 p-4">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-medium text-gray-300">{title}</h2>
        {count !== undefined && <span className="text-xs text-gray-600">{count}</span>}
      </div>
      {children}
    </div>
  );
}

function Th({ children }: { children: React.ReactNode }) {
  return <th className="text-left pb-2 pr-3 font-medium">{children}</th>;
}
function Td({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return <td className={`py-2 pr-3 ${className}`}>{children}</td>;
}
function Empty({ children }: { children: React.ReactNode }) {
  return <p className="text-gray-600 text-sm py-6 text-center">{children}</p>;
}
