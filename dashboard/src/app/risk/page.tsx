'use client';
import useSWR from 'swr';
import { useState } from 'react';
import { getRiskStatus, triggerEmergencyStop, resetEmergencyStop } from '@/lib/api';
import type { RiskEvent } from '@/lib/types';

function ProgressBar({ value, limit, pct }: { value: number; limit: number; pct: number }) {
  const filled = Math.min((Math.abs(value) / limit) * 100, 100);
  const color = filled > 80 ? 'bg-red-500' : filled > 50 ? 'bg-yellow-500' : 'bg-green-500';
  return (
    <div>
      <div className="flex justify-between text-xs text-gray-400 mb-1">
        <span>{(value * 100).toFixed(2)}%</span>
        <span>Limit {(limit * 100).toFixed(1)}%</span>
      </div>
      <div className="h-1.5 bg-gray-800 rounded-full overflow-hidden">
        <div className={`h-full rounded-full transition-all ${color}`} style={{ width: `${filled}%` }} />
      </div>
      <p className="text-[11px] text-gray-600 mt-0.5">{pct.toFixed(1)}% of limit used</p>
    </div>
  );
}

export default function RiskPage() {
  const { data: risk, mutate, error } = useSWR('risk-status-page', getRiskStatus, { refreshInterval: 3000 });
  const [reason, setReason] = useState('Manual dashboard trigger');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);

  async function action(fn: () => Promise<unknown>) {
    setBusy(true);
    setMsg(null);
    try {
      const r = await fn() as { message?: string };
      setMsg({ text: r?.message ?? 'Done', ok: true });
      await mutate();
    } catch (e) {
      setMsg({ text: String(e), ok: false });
    } finally {
      setBusy(false);
    }
  }

  if (error) {
    return (
      <div className="p-6">
        <div className="bg-red-500/10 border border-red-500/30 rounded-xl p-4 text-red-400 text-sm">
          Cannot connect to backend at localhost:8000.
        </div>
      </div>
    );
  }

  const limits = risk?.limits;
  const dailyPct = limits ? Math.abs(risk.daily_pnl) / limits.max_daily_loss_pct : 0;
  const weeklyPct = limits ? Math.abs(risk.weekly_pnl) / limits.max_weekly_loss_pct : 0;

  return (
    <div className="p-6 max-w-5xl">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-bold text-white">Risk Management</h1>
          <p className="text-sm text-gray-400 mt-0.5">Independent risk monitor — cannot be overridden</p>
        </div>
        {risk?.emergency_stop && (
          <span className="bg-red-500/15 text-red-400 text-sm px-3 py-1 rounded-full border border-red-500/30 font-medium animate-pulse">
            ⛔ Emergency Stop Active
          </span>
        )}
      </div>

      {/* Emergency stop panel */}
      <div className={`rounded-xl border p-5 mb-6 ${
        risk?.emergency_stop
          ? 'bg-red-500/10 border-red-500/30'
          : 'bg-gray-900 border-gray-800'
      }`}>
        <h2 className="text-sm font-medium text-gray-300 mb-1">Emergency Stop</h2>
        {risk?.emergency_stop ? (
          <>
            <p className="text-sm text-red-400 mb-1">
              Active — all new orders are blocked.
            </p>
            {risk.emergency_stop_reason && (
              <p className="text-xs text-gray-500 mb-3">Reason: {risk.emergency_stop_reason}</p>
            )}
            <button
              onClick={() => action(resetEmergencyStop)}
              disabled={busy}
              className="px-4 py-2 bg-green-600 hover:bg-green-500 text-white text-sm rounded-lg disabled:opacity-50 font-medium"
            >
              Reset Emergency Stop
            </button>
          </>
        ) : (
          <>
            <p className="text-sm text-gray-400 mb-3">
              Not active. All systems normal. Use only in an emergency.
            </p>
            <div className="flex gap-2">
              <input
                value={reason}
                onChange={e => setReason(e.target.value)}
                className="input flex-1 max-w-xs"
                placeholder="Reason…"
              />
              <button
                onClick={() => action(() => triggerEmergencyStop(reason))}
                disabled={busy}
                className="px-4 py-2 bg-red-700/60 hover:bg-red-700 text-red-200 text-sm rounded-lg border border-red-600/50 disabled:opacity-50 font-medium"
              >
                Trigger Emergency Stop
              </button>
            </div>
          </>
        )}
        {msg && (
          <p className={`mt-2 text-xs ${msg.ok ? 'text-green-400' : 'text-red-400'}`}>{msg.text}</p>
        )}
      </div>

      {/* Loss limits */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
        <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
          <h3 className="text-sm font-medium text-gray-300 mb-3">Daily Loss</h3>
          {limits && (
            <ProgressBar
              value={risk.daily_pnl}
              limit={limits.max_daily_loss_pct}
              pct={dailyPct * 100}
            />
          )}
        </div>
        <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
          <h3 className="text-sm font-medium text-gray-300 mb-3">Weekly Loss</h3>
          {limits && (
            <ProgressBar
              value={risk.weekly_pnl}
              limit={limits.max_weekly_loss_pct}
              pct={weeklyPct * 100}
            />
          )}
        </div>
      </div>

      {/* Hard limits table */}
      <div className="bg-gray-900 border border-gray-800 rounded-xl p-4 mb-6">
        <h2 className="text-sm font-medium text-gray-300 mb-3">Hard Limits</h2>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-y-3 gap-x-6 text-sm">
          {limits && [
            ['Max Daily Loss', `${(limits.max_daily_loss_pct * 100).toFixed(1)}%`],
            ['Max Weekly Loss', `${(limits.max_weekly_loss_pct * 100).toFixed(1)}%`],
            ['Risk Per Trade', `${(limits.risk_per_trade_pct * 100).toFixed(2)}%`],
            ['Leverage', limits.leverage_enabled ? '⚠ Enabled' : '✓ Disabled'],
            ['Paper Mode', limits.paper_trading_enabled ? '✓ Active' : '⚠ Off'],
            ['Real Money', '✓ Blocked'],
          ].map(([k, v]) => (
            <div key={k}>
              <p className="text-xs text-gray-500">{k}</p>
              <p className={`font-medium mt-0.5 ${
                v === '⚠ Enabled' || v === '⚠ Off' ? 'text-yellow-400' : 'text-gray-200'
              }`}>{v}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Recent events */}
      <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
        <h2 className="text-sm font-medium text-gray-300 mb-3">
          Recent Events{risk?.recent_events?.length ? ` (${risk.recent_events.length})` : ''}
        </h2>
        {!risk?.recent_events?.length ? (
          <p className="text-gray-600 text-sm py-4 text-center">No recent risk events</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-gray-800">
                <th className="text-left pb-2 pr-3">Type</th>
                <th className="text-left pb-2 pr-3">Severity</th>
                <th className="text-left pb-2 pr-3">Message</th>
                <th className="text-left pb-2">Time</th>
              </tr>
            </thead>
            <tbody>
              {risk.recent_events.map((e: RiskEvent) => (
                <tr key={e.id} className="border-b border-gray-800/50">
                  <td className="py-2 pr-3 text-gray-300">{e.event_type}</td>
                  <td className="py-2 pr-3">
                    <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                      e.severity === 'critical' ? 'bg-red-500/20 text-red-400' :
                      e.severity === 'warning' ? 'bg-yellow-500/20 text-yellow-400' :
                      'bg-gray-700 text-gray-400'
                    }`}>{e.severity}</span>
                  </td>
                  <td className="py-2 pr-3 text-gray-400 max-w-xs truncate">{e.message}</td>
                  <td className="py-2 text-gray-600">{new Date(e.created_at).toLocaleTimeString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
