import { useCallback, useEffect, useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  BookOpenCheck,
  Check,
  ChevronRight,
  CircleAlert,
  Clock3,
  FileCode2,
  KeyRound,
  LayoutDashboard,
  MessageSquareText,
  RefreshCw,
  Search,
  Settings,
  Sparkles,
  Users,
  X,
} from 'lucide-react';
import { adminApi, getAdminKey, setAdminKey } from './api';
import type { Client, Feedback, Plan, Summary } from './types';

type Tab = 'overview' | 'plans' | 'feedback' | 'users' | 'settings';

const tabLabels: Record<Tab, string> = {
  overview: '总览',
  plans: '安装方案',
  feedback: '用户反馈',
  users: '匿名用户',
  settings: '连接设置',
};

const navItems: Array<{ id: Tab; label: string; icon: typeof LayoutDashboard }> = [
  { id: 'overview', label: '总览', icon: LayoutDashboard },
  { id: 'plans', label: '安装方案', icon: FileCode2 },
  { id: 'feedback', label: '用户反馈', icon: MessageSquareText },
  { id: 'users', label: '匿名用户', icon: Users },
  { id: 'settings', label: '连接设置', icon: Settings },
];

const dateText = (value: string) =>
  new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value));

export default function App() {
  const [tab, setTab] = useState<Tab>('overview');
  const [summary, setSummary] = useState<Summary | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [feedback, setFeedback] = useState<Feedback[]>([]);
  const [users, setUsers] = useState<Client[]>([]);
  const [selectedPlan, setSelectedPlan] = useState<Plan | null>(null);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [keyDraft, setKeyDraft] = useState(getAdminKey());

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [summaryData, planData, feedbackData, userData] = await Promise.all([
        adminApi.summary(),
        adminApi.plans(),
        adminApi.feedback(),
        adminApi.users(),
      ]);
      setSummary(summaryData);
      setPlans(planData.items);
      setFeedback(feedbackData.items);
      setUsers(userData.items);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '管理后台连接失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const filteredPlans = useMemo(() => {
    const needle = search.toLowerCase().trim();
    return needle ? plans.filter((plan) => `${plan.display_name} ${plan.version} ${plan.platform}`.toLowerCase().includes(needle)) : plans;
  }, [plans, search]);

  const changePlanStatus = async (plan: Plan, status: Plan['status']) => {
    await adminApi.planStatus(plan.id, status);
    setPlans((items) => items.map((item) => item.id === plan.id ? { ...item, status } : item));
  };

  const changeFeedbackStatus = async (item: Feedback, status: Feedback['status']) => {
    await adminApi.feedbackStatus(item.id, status);
    setFeedback((items) => items.map((row) => row.id === item.id ? { ...row, status } : row));
  };

  return (
    <div className="admin-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">装</div>
          <div><strong>萌新安装管家</strong><span>管理驾驶舱</span></div>
        </div>
        <nav aria-label="后台导航">
          {navItems.map(({ id, label, icon: Icon }) => (
            <button key={id} className={tab === id ? 'nav-item active' : 'nav-item'} onClick={() => setTab(id)}>
              <Icon size={19} /><span>{label}</span>
              {id === 'feedback' && (summary?.feedback.pending || 0) > 0 && <b>{summary?.feedback.pending}</b>}
            </button>
          ))}
        </nav>
        <div className="sidebar-joke">
          <Sparkles size={20} />
          <p>帮萌新把软件装明白。</p>
          <span>没有玄学，只有日志。</span>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div><span className="eyebrow">OPERATIONS / {tab.toUpperCase()}</span><h1>{tabLabels[tab]}</h1></div>
          <button className="icon-button" onClick={() => void load()} aria-label="刷新数据" disabled={loading}>
            <RefreshCw size={20} className={loading ? 'spin' : ''} />
          </button>
        </header>

        {error && <div className="error-banner"><CircleAlert size={19} /><span>{error}</span><button onClick={() => setTab('settings')}>检查设置</button></div>}
        {loading && !summary ? <LoadingView /> : (
          <>
            {tab === 'overview' && <Overview summary={summary} plans={plans} feedback={feedback} onOpenPlan={setSelectedPlan} />}
            {tab === 'plans' && (
              <PlansView plans={filteredPlans} search={search} setSearch={setSearch} onOpen={setSelectedPlan} onStatus={changePlanStatus} />
            )}
            {tab === 'feedback' && <FeedbackView items={feedback} onStatus={changeFeedbackStatus} />}
            {tab === 'users' && <UsersView items={users} />}
            {tab === 'settings' && (
              <SettingsView value={keyDraft} onChange={setKeyDraft} onSave={() => { setAdminKey(keyDraft.trim()); void load(); }} />
            )}
          </>
        )}
      </main>
      {selectedPlan && <PlanDrawer plan={selectedPlan} onClose={() => setSelectedPlan(null)} />}
    </div>
  );
}

function LoadingView() {
  return <div className="loading-view"><div className="loader">装</div><p>正在把数据拧紧一点…</p></div>;
}

function Overview({ summary, plans, feedback, onOpenPlan }: { summary: Summary | null; plans: Plan[]; feedback: Feedback[]; onOpenPlan: (plan: Plan) => void }) {
  const effective = summary?.feedback.total ? Math.round(((summary.feedback.effective || 0) / summary.feedback.total) * 100) : 0;
  const cards = [
    { label: '方案总数', value: summary?.plans.total || 0, sub: `${summary?.plans.uses || 0} 次生成 / 复用`, icon: BookOpenCheck, color: 'yellow' },
    { label: '有效率', value: `${effective}%`, sub: `${summary?.feedback.total || 0} 条用户反馈`, icon: Check, color: 'green' },
    { label: '待处理', value: summary?.feedback.pending || 0, sub: '别让吐槽长蘑菇', icon: Clock3, color: 'coral' },
    { label: '匿名用户', value: summary?.users.total || 0, sub: '只记设备，不记姓名', icon: Users, color: 'blue' },
  ];
  return (
    <div className="content-stack">
      <section className="hero-card">
        <div><span className="pill">系统在线</span><h2>安装世界，今天也没有冒烟。</h2><p>方案、反馈和设备状态都在这里，异常会自己举手。</p></div>
        <div className="hero-sticker"><span>{summary?.plans.uses || 0}</span><small>累计服务</small></div>
      </section>
      <section className="stat-grid">
        {cards.map(({ label, value, sub, icon: Icon, color }) => (
          <article className={`stat-card ${color}`} key={label}><div className="stat-icon"><Icon size={22} /></div><span>{label}</span><strong>{value}</strong><small>{sub}</small></article>
        ))}
      </section>
      <section className="split-grid">
        <div className="panel-card">
          <div className="section-title"><div><span>RECENT PLANS</span><h3>最近方案</h3></div></div>
          <div className="compact-list">
            {plans.slice(0, 5).map((plan) => (
              <button key={plan.id} onClick={() => onOpenPlan(plan)}><PlatformBadge value={plan.platform} /><span><b>{plan.display_name}</b><small>{plan.version} · {plan.source}</small></span><em>{plan.use_count} 次</em><ChevronRight size={17} /></button>
            ))}
            {!plans.length && <Empty text="还没有方案，等第一位勇士来安装。" />}
          </div>
        </div>
        <div className="panel-card">
          <div className="section-title"><div><span>FEEDBACK PULSE</span><h3>反馈脉搏</h3></div></div>
          <div className="feedback-pulse">
            {feedback.slice(0, 4).map((item) => <div key={item.id}><span className={item.rating === 'effective' ? 'mood good' : 'mood bad'}>{item.rating === 'effective' ? '有用' : '翻车'}</span><p>{item.comment || '用户只按了按钮，什么也没说。'}</p><small>{item.display_name} · {dateText(item.created_at)}</small></div>)}
            {!feedback.length && <Empty text="目前风平浪静，反馈箱还是空的。" />}
          </div>
        </div>
      </section>
    </div>
  );
}

function PlansView({ plans, search, setSearch, onOpen, onStatus }: { plans: Plan[]; search: string; setSearch: (value: string) => void; onOpen: (plan: Plan) => void; onStatus: (plan: Plan, status: Plan['status']) => Promise<void> }) {
  return <div className="panel-card table-panel">
    <div className="table-toolbar"><div><span className="eyebrow">PLAN LIBRARY</span><h2>所有安装方案</h2></div><label className="search-box"><Search size={18} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜软件、版本或平台" /></label></div>
    <div className="data-table" role="table">
      <div className="table-row table-head" role="row"><span>软件</span><span>平台</span><span>来源</span><span>调用</span><span>状态</span><span>操作</span></div>
      {plans.map((plan) => <div className="table-row" role="row" key={plan.id}>
        <button className="software-cell" onClick={() => onOpen(plan)}><span className="software-avatar">{plan.display_name.slice(0, 1)}</span><span><b>{plan.display_name}</b><small>{plan.version} · {plan.architecture}</small></span></button>
        <PlatformBadge value={plan.platform} /><span className={`source-tag ${plan.source}`}>{plan.source === 'ai' ? 'AI 生成' : plan.source === 'fallback' ? '安全兜底' : plan.source}</span><b>{plan.use_count}</b><span className={`status ${plan.status}`}>{plan.status}</span>
        <select aria-label={`修改 ${plan.display_name} 状态`} value={plan.status} onChange={(event) => void onStatus(plan, event.target.value as Plan['status'])}><option value="active">启用</option><option value="hidden">隐藏</option><option value="archived">归档</option></select>
      </div>)}
      {!plans.length && <Empty text="没有匹配的方案。" />}
    </div>
  </div>;
}

function FeedbackView({ items, onStatus }: { items: Feedback[]; onStatus: (item: Feedback, status: Feedback['status']) => Promise<void> }) {
  return <div className="cards-list">
    {items.map((item) => <article className="feedback-card" key={item.id}>
      <div className={item.rating === 'effective' ? 'rating-icon good' : 'rating-icon bad'}>{item.rating === 'effective' ? '稳' : '歪'}</div>
      <div className="feedback-main"><div><b>{item.display_name} {item.version}</b><PlatformBadge value={item.platform} /></div><p>{item.comment || '没有文字反馈（沉默也是一种反馈）。'}</p><small>{dateText(item.created_at)} · 设备 {item.client_id.slice(0, 8)}</small></div>
      <select value={item.status} aria-label="反馈处理状态" onChange={(event) => void onStatus(item, event.target.value as Feedback['status'])}><option value="new">待处理</option><option value="reviewed">已查看</option><option value="resolved">已解决</option></select>
    </article>)}
    {!items.length && <div className="panel-card"><Empty text="反馈箱空空如也，先喝口水。" /></div>}
  </div>;
}

function UsersView({ items }: { items: Client[] }) {
  return <div className="panel-card table-panel"><div className="table-toolbar"><div><span className="eyebrow">ANONYMOUS DEVICES</span><h2>匿名用户设备</h2><p>只保存客户端随机 ID 与运行环境。</p></div></div><div className="user-grid">
    {items.map((item) => <article key={item.id}><PlatformBadge value={item.platform} /><b>{item.id.slice(0, 8)}…</b><span>{item.architecture} · App {item.app_version}</span><small>最近：{dateText(item.last_seen)}</small></article>)}
    {!items.length && <Empty text="还没有客户端报到。" />}
  </div></div>;
}

function SettingsView({ value, onChange, onSave }: { value: string; onChange: (value: string) => void; onSave: () => void }) {
  return <section className="settings-card"><div className="key-illustration"><KeyRound size={34} /></div><span className="eyebrow">LOCAL ADMIN ACCESS</span><h2>管理员连接密钥</h2><p>密钥只保存在当前浏览器。服务端地址由构建环境中的 `VITE_API_BASE_URL` 控制。</p><label><span>Admin API Key</span><input type="password" value={value} onChange={(event) => onChange(event.target.value)} /></label><button className="primary-button" onClick={onSave}>保存并重新连接</button></section>;
}

function PlanDrawer({ plan, onClose }: { plan: Plan; onClose: () => void }) {
  return <div className="drawer-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><aside className="drawer" aria-label="方案详情"><header><div><span className="eyebrow">PLAN DETAIL</span><h2>{plan.display_name} {plan.version}</h2><div className="drawer-meta"><PlatformBadge value={plan.platform} /><span>{plan.architecture}</span><span>{plan.source}</span></div></div><button className="icon-button" onClick={onClose} aria-label="关闭"><X /></button></header><div className="markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]}>{plan.markdown}</ReactMarkdown></div></aside></div>;
}

function PlatformBadge({ value }: { value: string }) {
  const label = value === 'windows' ? 'Windows' : value === 'macos' ? 'macOS' : 'Linux';
  return <span className={`platform ${value}`}>{label}</span>;
}

function Empty({ text }: { text: string }) {
  return <div className="empty-state"><span>◌</span><p>{text}</p></div>;
}
