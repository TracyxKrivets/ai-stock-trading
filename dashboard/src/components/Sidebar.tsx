'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  LayoutDashboard, TrendingUp, Shield, BarChart2, Brain,
} from 'lucide-react';

const NAV = [
  { href: '/',          label: 'Overview',       icon: LayoutDashboard },
  { href: '/paper',     label: 'Paper Trading',  icon: TrendingUp },
  { href: '/risk',      label: 'Risk',           icon: Shield },
  { href: '/backtests', label: 'Backtests',      icon: BarChart2 },
  { href: '/ai',        label: 'AI Research',    icon: Brain },
];

export default function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="w-56 shrink-0 bg-gray-900 border-r border-gray-800 flex flex-col h-screen sticky top-0">
      <div className="p-4 border-b border-gray-800">
        <p className="font-bold text-white text-sm leading-tight">AI Stock Trader</p>
        <span className="text-[11px] text-yellow-500/80 font-medium mt-0.5 block">
          ⚠ Paper Trading Mode
        </span>
      </div>

      <nav className="p-2 flex-1">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === '/' ? pathname === '/' : pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm mb-0.5 transition-colors ${
                active
                  ? 'bg-blue-500/15 text-blue-400 font-medium'
                  : 'text-gray-400 hover:text-gray-200 hover:bg-gray-800'
              }`}
            >
              <Icon size={15} />
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="p-3 border-t border-gray-800">
        <p className="text-[11px] text-gray-600">Backend: localhost:8000</p>
        <p className="text-[11px] text-gray-600 mt-0.5">No real money at risk</p>
      </div>
    </aside>
  );
}
