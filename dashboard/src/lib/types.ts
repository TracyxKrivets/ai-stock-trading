export interface Portfolio {
  id: number;
  cash_balance: string;
  total_value: string;
  daily_pnl: string;
  weekly_pnl: string;
}

export interface Position {
  id: number;
  symbol: string;
  market: string;
  quantity: string;
  avg_entry_price: string;
  current_price: string | null;
  unrealized_pnl: string | null;
  strategy_type: string;
}

export interface Order {
  id: number;
  symbol: string;
  side: string;
  quantity: string;
  status: string;
  strategy_type: string;
  created_at: string;
}

export interface PaperStatus {
  is_running: boolean;
  portfolio: Portfolio | null;
  positions: Position[];
  recent_orders: Order[];
  daily_pnl: string;
  weekly_pnl: string;
}

export interface RiskLimit {
  max_daily_loss_pct: number;
  max_weekly_loss_pct: number;
  risk_per_trade_pct: number;
  leverage_enabled: boolean;
  paper_trading_enabled: boolean;
}

export interface RiskEvent {
  id: number;
  event_type: string;
  severity: string;
  message: string;
  created_at: string;
}

export interface RiskStatus {
  emergency_stop: boolean;
  emergency_stop_reason: string | null;
  daily_pnl: number;
  weekly_pnl: number;
  daily_loss_limit: number;
  weekly_loss_limit: number;
  limits: RiskLimit;
  recent_events: RiskEvent[];
}

export interface BacktestSummary {
  id: number;
  symbol: string;
  market: string;
  strategy_name: string;
  initial_capital: string;
  final_capital: string;
  total_return_pct: number;
  n_trades: number;
  win_rate: number;
  created_at: string;
}

export interface BacktestTrade {
  entry_bar_idx: number;
  exit_bar_idx: number;
  entry_price: string;
  exit_price: string;
  pnl: string;
  pnl_pct: number;
  exit_reason: string;
}

export interface BacktestDetail extends BacktestSummary {
  profit_factor: number;
  max_drawdown_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  equity_curve: number[];
  trades: BacktestTrade[];
}

export interface BacktestRunResult {
  backtest_id: number;
  symbol: string;
  market: string;
  strategy_name: string;
  initial_capital: string;
  final_capital: string;
  total_return_pct: number;
  n_trades: number;
  n_winning: number;
  n_losing: number;
  win_rate: number;
  avg_win_pct: number;
  avg_loss_pct: number;
  profit_factor: number;
  max_drawdown_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  equity_curve: number[];
  trades: BacktestTrade[];
}

export interface AIProvider {
  name: string;
  model: string;
  is_available: boolean;
  is_default: boolean;
}

export interface AIResearchRecord {
  id: number;
  provider: string;
  research_type: string;
  subject: string;
  prompt_tokens: number;
  completion_tokens: number;
  result_preview: string;
  created_at: string;
}
