import { isValidElement, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleStop,
  Clipboard,
  Download,
  ExternalLink,
  FolderOpen,
  LoaderCircle,
  MessageCircleMore,
  MonitorCog,
  PackageCheck,
  Search,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  ThumbsDown,
  ThumbsUp,
  X,
  Zap,
} from 'lucide-react';
import { api } from './api';
import type { CatalogItem, ParsedSoftware, Plan, Platform, VersionInfo } from './types';

const platformLabels: Record<Platform, string> = { windows: 'Windows', macos: 'macOS', linux: 'Linux' };

const quickColors = ['lemon', 'mint', 'lavender', 'peach'];

function versionSourceLabel(info: VersionInfo) {
  const source = info.source === 'cache' ? info.source_detail : info.source;
  if (source.startsWith('official')) return info.source === 'cache' ? '官网缓存' : '官网实时';
  if (source.startsWith('web-search')) return info.source === 'cache' ? '联网搜索缓存' : '联网搜索';
  if (source.includes('winget') || source.startsWith('package-manager')) return '系统软件源';
  if (source.startsWith('catalog')) return '内置版本快照';
  if (source.startsWith('ai')) return 'AI 推断';
  return '通用兜底';
}

function versionSourceTone(info: VersionInfo) {
  const source = info.source === 'cache' ? info.source_detail : info.source;
  if (source.startsWith('official')) return 'verified';
  if (source.startsWith('web-search')) return 'searched';
  if (source.startsWith('ai')) return 'inferred';
  return 'fallback';
}

function browserPlatform(): Platform {
  const value = navigator.userAgent.toLowerCase();
  if (value.includes('mac')) return 'macos';
  if (value.includes('linux')) return 'linux';
  return 'windows';
}

export default function App() {
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [query, setQuery] = useState('');
  const [parsed, setParsed] = useState<ParsedSoftware | null>(null);
  const [platform, setPlatform] = useState<Platform>(browserPlatform());
  const [architecture, setArchitecture] = useState('x64');
  const [appVersion, setAppVersion] = useState('1.0.0');
  const [canExecute, setCanExecute] = useState(Boolean(window.installer));
  const [versions, setVersions] = useState<string[]>([]);
  const [version, setVersion] = useState('');
  const [versionInfo, setVersionInfo] = useState<VersionInfo | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [installOpen, setInstallOpen] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const [logs, setLogs] = useState<Array<InstallerLog>>([]);
  const [job, setJob] = useState<{ id: string; supportsCancel: boolean } | null>(null);
  const [installResult, setInstallResult] = useState<InstallerDone | null>(null);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [toast, setToast] = useState('');

  useEffect(() => {
    void api.catalog().then((data) => setCatalog(data.items)).catch((caught) => setError(caught.message));
    if (window.installer) {
      void window.installer.getSystemInfo().then((info) => {
        setPlatform(info.platform); setArchitecture(info.architecture); setAppVersion(info.appVersion); setCanExecute(info.canExecute);
      });
      const offLog = window.installer.onLog((entry) => setLogs((items) => [...items, entry]));
      const offDone = window.installer.onDone((result) => { setInstallResult(result); setJob(null); });
      return () => { offLog(); offDone(); };
    }
  }, []);

  useEffect(() => { if (!toast) return; const id = setTimeout(() => setToast(''), 2200); return () => clearTimeout(id); }, [toast]);

  const selectSoftware = async (text: string) => {
    if (!text.trim()) return;
    setBusy(true); setError(''); setPlan(null); setQuery(text);
    try {
      const found = await api.parse(text);
      setParsed(found);
      const result = await api.versions(found.package_name || found.software, platform, found.source);
      setVersions(result.versions);
      setVersion(result.stable || result.versions[0]);
      setVersionInfo(result);
    } catch (caught) { setError(caught instanceof Error ? caught.message : '搜索失败'); }
    finally { setBusy(false); }
  };

  const changePlatform = async (next: Platform) => {
    setPlatform(next); setPlan(null);
    if (!parsed) return;
    setBusy(true); setError('');
    try {
      const result = await api.versions(parsed.package_name || parsed.software, next, parsed.source);
      setVersions(result.versions); setVersion(result.stable || result.versions[0]);
      setVersionInfo(result);
    } catch (caught) { setError(caught instanceof Error ? caught.message : '版本获取失败'); }
    finally { setBusy(false); }
  };

  const generate = async () => {
    if (!parsed || !version) return;
    setBusy(true); setError('');
    try {
      const result = await api.generate({ query, software: parsed.software, version, platform, architecture, appVersion });
      setPlan(result); window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (caught) { setError(caught instanceof Error ? caught.message : '方案生成失败'); }
    finally { setBusy(false); }
  };

  const reset = () => { setPlan(null); setParsed(null); setVersions([]); setVersion(''); setVersionInfo(null); setQuery(''); setError(''); };

  const runInstall = async (elevated: boolean, installDirectory?: string) => {
    if (!plan?.script || !window.installer) return;
    setInstallOpen(false); setLogOpen(true); setLogs([]); setInstallResult(null);
    try {
      const result = await window.installer.run({ script: plan.script, shell: plan.script_shell, displayName: `${plan.display_name} ${plan.version}`, elevated, installDirectory, installDirectoryStrategy: plan.install_directory || undefined });
      setJob({ id: result.jobId, supportsCancel: result.supportsCancel });
    } catch (caught) {
      setLogs([{ jobId: 'error', stream: 'stderr', text: caught instanceof Error ? caught.message : '无法启动脚本', timestamp: Date.now() }]);
      setInstallResult({ jobId: 'error', code: 1, signal: null, cancelled: false, elevated });
    }
  };

  return <div className="app-shell">
    <header className="app-header">
      <button className="logo" onClick={reset}><span>萌</span><div><b>萌新安装管家</b><small>帮萌新把软件装明白</small></div></button>
      <div className="system-pill"><MonitorCog size={16} /><span>{platformLabels[platform]} · {architecture}</span><i className={canExecute ? 'online' : ''} /></div>
    </header>
    <main>
      {!plan ? (
        <SearchFlow catalog={catalog} query={query} setQuery={setQuery} parsed={parsed} platform={platform} versions={versions} version={version} versionInfo={versionInfo} setVersion={setVersion} busy={busy} error={error} onSearch={selectSoftware} onPlatform={changePlatform} onGenerate={generate} />
      ) : (
        <PlanView plan={plan} canExecute={canExecute && platform !== 'linux'} onBack={() => setPlan(null)} onInstall={() => setInstallOpen(true)} onFeedback={() => setFeedbackOpen(true)} onToast={setToast} />
      )}
    </main>
    <footer><span>萌新安装管家 v{appVersion}</span><span>脚本执行前，请先看看它要干什么。机器是你的，决定也是。</span></footer>
    {installOpen && plan && <InstallConfirm plan={plan} onClose={() => setInstallOpen(false)} onRun={runInstall} />}
    {logOpen && <LogDrawer logs={logs} job={job} result={installResult} onClose={() => setLogOpen(false)} onCancel={() => job && window.installer?.cancel(job.id)} />}
    {feedbackOpen && plan && <FeedbackModal plan={plan} onClose={() => setFeedbackOpen(false)} onDone={(message) => { setFeedbackOpen(false); setToast(message); }} />}
    {toast && <div className="toast"><CheckCircle2 size={18} />{toast}</div>}
  </div>;
}

function SearchFlow({ catalog, query, setQuery, parsed, platform, versions, version, versionInfo, setVersion, busy, error, onSearch, onPlatform, onGenerate }: {
  catalog: CatalogItem[]; query: string; setQuery: (value: string) => void; parsed: ParsedSoftware | null; platform: Platform; versions: string[]; version: string; versionInfo: VersionInfo | null; setVersion: (value: string) => void; busy: boolean; error: string; onSearch: (value: string) => void; onPlatform: (value: Platform) => void; onGenerate: () => void;
}) {
  const compatible = (item: CatalogItem) => !item.platforms || item.platforms.includes(platform);
  return <>
    <section className="search-hero">
      <div className="hero-copy"><div className="kicker"><Sparkles size={15} />一键装好，少走弯路</div><h1>想装什么？<br /><em>说人话就行。</em></h1><p>软件名、版本、平台都交给我们。你负责按按钮，电脑负责忙。</p></div>
      <div className="mascot" aria-hidden="true"><div className="mascot-box"><span className="eye left" /><span className="eye right" /><i /></div><div className="mascot-shadow" /></div>
    </section>
    <form className="main-search" onSubmit={(event) => { event.preventDefault(); void onSearch(query); }}><Search size={24} /><input autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder="比如：我想装 MySQL" aria-label="输入要安装的软件" /><button disabled={busy || !query.trim()}>{busy ? <LoaderCircle className="spin" /> : <>找一找 <ChevronRight size={18} /></>}</button></form>
    {error && <div className="inline-error"><AlertTriangle size={18} />{error}</div>}

    {!parsed ? <section className="quick-section"><div className="section-heading"><div><span>POPULAR PICKS</span><h2>常用软件，点一下就开装</h2></div><small>{catalog.length} 个预置方案</small></div><div className="quick-grid">
      {catalog.map((item, index) => <button disabled={!compatible(item)} key={item.id} className={quickColors[index % quickColors.length]} onClick={() => void onSearch(item.name)}><span className="quick-icon">{item.name.slice(0, 1)}</span><div><b>{item.name}</b><small>{compatible(item) ? item.category : `不支持 ${platformLabels[platform]}`}</small></div><ChevronRight size={17} /></button>)}
    </div></section> : <section className="configure-card"><div className="configure-head"><div className="software-badge">{parsed.name.slice(0, 1)}</div><div><span>识别到的软件</span><h2>{parsed.name}</h2><small>{parsed.recognized_by === 'catalog' ? '来自预置目录' : parsed.recognized_by === 'ai' ? 'AI 已帮你提炼' : '按原始输入处理'}</small></div><button onClick={() => void onSearch(query)} disabled={busy}>重新识别</button></div>
      <div className="configure-grid"><div className="option-group"><label>目标系统</label><div className="segmented">{(['windows', 'macos', 'linux'] as Platform[]).map((item) => <button className={platform === item ? 'selected' : ''} onClick={() => void onPlatform(item)} key={item}>{platformLabels[item]}{platform === item && <Check size={14} />}</button>)}</div></div><div className="option-group"><div className="version-label"><label htmlFor="version">软件版本</label>{versionInfo && (versionInfo.source_url ? <a className={versionSourceTone(versionInfo)} href={versionInfo.source_url} target="_blank" rel="noreferrer" title={versionInfo.source_detail}>{versionSourceLabel(versionInfo)}<ExternalLink size={11} /></a> : <span className={versionSourceTone(versionInfo)} title={versionInfo.source_detail}>{versionSourceLabel(versionInfo)}</span>)}</div><select id="version" value={version} onChange={(event) => setVersion(event.target.value)} disabled={busy}>{versions.map((item, index) => <option key={item} value={item}>{item}{index === 0 ? '（最新稳定版）' : ''}</option>)}</select></div></div>
      <div className="generate-row"><div><ShieldCheck size={19} /><span>方案会经过结构检查，安装前仍建议阅读脚本。</span></div><button className="primary-cta" disabled={busy || !version} onClick={() => void onGenerate()}>{busy ? <><LoaderCircle className="spin" />正在忙活</> : <><Zap size={19} />生成安装方案</>}</button></div>
    </section>}
  </>;
}

function PlanView({ plan, canExecute, onBack, onInstall, onFeedback, onToast }: { plan: Plan; canExecute: boolean; onBack: () => void; onInstall: () => void; onFeedback: () => void; onToast: (value: string) => void }) {
  const official = !plan.script;
  return <div className="plan-layout"><section className="plan-top"><button className="back-button" onClick={onBack}><ArrowLeft size={18} />换个软件</button><div className="plan-title"><div className="software-big">{plan.display_name.slice(0, 1)}</div><div><span>{plan.cached ? '缓存方案 · 秒开' : plan.source === 'ai' ? 'AI 新鲜生成' : '安全兜底方案'}</span><h1>{plan.display_name} <em>{plan.version}</em></h1><p>{platformLabels[plan.platform]} · {plan.architecture}</p></div></div><div className="plan-actions">{!official && <button className="copy-all" onClick={() => { void navigator.clipboard.writeText(plan.script); onToast('脚本已复制，粘贴时也要保持清醒'); }}><Clipboard size={18} />复制脚本</button>}<button className="install-button" disabled={official || !canExecute} onClick={onInstall}>{official ? <><ExternalLink size={19} />请走官方下载</> : !canExecute ? <><TerminalSquare size={19} />当前环境仅可复制</> : <><Download size={19} />一键安装</>}</button></div></section>
    <div className="plan-columns"><aside className="plan-toc"><div><PackageCheck size={21} /><b>安装清单</b></div>{['安装前确认', '一键安装', '运行说明', '安装验证', '执行后建议', '常见问题'].map((item, index) => <a href={`#${item}`} key={item}><span>{index + 1}</span>{item}</a>)}<button onClick={onFeedback}><MessageCircleMore size={17} />这个方案靠谱吗？</button></aside><article className="markdown-card"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{ h2: ({ children }) => <h2 id={String(children)}>{children}</h2>, a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer">{children}<ExternalLink size={14} /></a>, pre: ({ children }) => <CodeBlock onCopied={() => onToast('代码已复制，稳稳的')} >{children}</CodeBlock> }}>{plan.markdown}</ReactMarkdown><div className="plan-end"><span>✓</span><b>方案到底啦</b><p>先看懂，再执行。看不懂的那行尤其要看。</p></div></article></div>
  </div>;
}

function CodeBlock({ children, onCopied }: { children?: ReactNode; onCopied: () => void }) {
  const code = isValidElement<{ children?: ReactNode; className?: string }>(children) ? String(children.props.children || '').replace(/\n$/, '') : '';
  const language = isValidElement<{ className?: string }>(children) ? children.props.className?.replace('language-', '') : '';
  return <div className="code-block"><div className="code-toolbar"><span><TerminalSquare size={15} />{language || 'script'}</span><button onClick={() => { void navigator.clipboard.writeText(code); onCopied(); }}><Clipboard size={15} />复制</button></div><pre>{children}</pre></div>;
}

function InstallConfirm({ plan, onClose, onRun }: { plan: Plan; onClose: () => void; onRun: (elevated: boolean, installDirectory?: string) => void }) {
  const [elevated, setElevated] = useState(false);
  const [installDirectory, setInstallDirectory] = useState('');
  const [choosingDirectory, setChoosingDirectory] = useState(false);
  const [directoryError, setDirectoryError] = useState('');
  const chooseDirectory = async () => {
    if (!window.installer) return;
    setChoosingDirectory(true); setDirectoryError('');
    try {
      const result = await window.installer.chooseDirectory();
      if (!result.canceled && result.path) setInstallDirectory(result.path);
    } catch (caught) {
      setDirectoryError(caught instanceof Error ? caught.message : '无法选择安装目录');
    } finally {
      setChoosingDirectory(false);
    }
  };
  return <Modal onClose={onClose}><div className="modal-icon warning"><ShieldCheck /></div><h2>准备让电脑自己动手</h2><p>即将执行 <b>{plan.display_name} {plan.version}</b> 的 {plan.script_shell} 脚本。执行日志会实时显示。</p>{plan.platform === 'windows' && plan.install_directory && <div className="install-location"><label htmlFor="install-directory">安装位置</label><div><input id="install-directory" readOnly value={installDirectory} placeholder="由软件安装器选择默认位置" title={installDirectory} /><button type="button" onClick={() => void chooseDirectory()} disabled={choosingDirectory}><FolderOpen size={17} />{choosingDirectory ? '正在打开…' : '选择目录'}</button>{installDirectory && <button type="button" className="clear-location" onClick={() => setInstallDirectory('')} aria-label="恢复默认安装位置"><X size={16} /></button>}</div><small>该软件支持精确指定安装位置；完成后会核对目标目录中的关键文件，路径不一致将判定为失败。</small>{directoryError && <span className="directory-error"><AlertTriangle size={14} />{directoryError}</span>}</div>}<label className="elevated-check"><input type="checkbox" checked={elevated} onChange={(event) => setElevated(event.target.checked)} /><span><b>使用系统管理员权限</b><small>仅在普通执行提示“权限不足”时勾选；系统将再次弹窗确认。</small></span></label><div className="modal-note"><AlertTriangle size={17} />执行前请确认已保存其他工作。安装软件会修改 PATH 或系统目录。</div><div className="modal-buttons"><button onClick={onClose}>我再看看</button><button className="danger-cta" onClick={() => onRun(elevated, installDirectory || undefined)}><Zap size={17} />确认执行</button></div></Modal>;
}

function LogDrawer({ logs, job, result, onClose, onCancel }: { logs: InstallerLog[]; job: { id: string; supportsCancel: boolean } | null; result: InstallerDone | null; onClose: () => void; onCancel: () => void }) {
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: 'smooth' }); }, [logs]);
  const success = result?.code === 0 && !result.cancelled;
  return <div className="drawer-layer"><aside className="log-drawer"><header><div><span className={job ? 'live-dot' : result && success ? 'done-dot' : 'fail-dot'} /><div><b>{job ? '安装进行中' : success ? '安装完成' : result?.cancelled ? '安装已取消' : '安装结束，有点状况'}</b><small>{job ? '日志正在实时滚动' : `退出代码：${result?.code ?? '-'}`}</small></div></div><button onClick={onClose} aria-label="关闭日志"><X /></button></header><div className="terminal-log">{logs.map((entry, index) => <div key={`${entry.timestamp}-${index}`} className={entry.stream}><span>{entry.stream === 'stderr' ? 'ERR' : entry.stream === 'system' ? 'SYS' : '$'}</span><pre>{entry.text}</pre></div>)}{!logs.length && <p className="waiting">正在准备脚本环境…</p>}<div ref={bottom} /></div><footer>{job && job.supportsCancel ? <button className="stop-button" onClick={onCancel}><CircleStop size={18} />停止执行</button> : job ? <span>提权安装由系统接管，请等待当前步骤结束。</span> : <button className={success ? 'success-close' : 'close-button'} onClick={onClose}>{success ? '好耶，收工' : '关闭日志'}</button>}</footer></aside></div>;
}

function FeedbackModal({ plan, onClose, onDone }: { plan: Plan; onClose: () => void; onDone: (message: string) => void }) {
  const [rating, setRating] = useState<'effective' | 'ineffective' | null>(null); const [comment, setComment] = useState(''); const [sending, setSending] = useState(false); const [error, setError] = useState('');
  const submit = async () => { if (!rating) return; setSending(true); setError(''); try { const result = await api.feedback(plan.id, rating, comment); onDone(result.message); } catch (caught) { setError(caught instanceof Error ? caught.message : '提交失败'); } finally { setSending(false); } };
  return <Modal onClose={onClose}><div className="modal-icon"><MessageCircleMore /></div><h2>这次装得怎么样？</h2><p>你的反馈会直接出现在管理后台，帮后面的人少踩一颗钉子。</p><div className="rating-buttons"><button className={rating === 'effective' ? 'selected good' : ''} onClick={() => setRating('effective')}><ThumbsUp />有效，装上了</button><button className={rating === 'ineffective' ? 'selected bad' : ''} onClick={() => setRating('ineffective')}><ThumbsDown />无效，翻车了</button></div><textarea value={comment} onChange={(event) => setComment(event.target.value)} maxLength={1000} placeholder="可选：发生了什么？把报错最后几行贴过来也行。" />{error && <div className="inline-error"><AlertTriangle size={16} />{error}</div>}<div className="modal-buttons"><button onClick={onClose}>取消</button><button className="primary-dark" disabled={!rating || sending} onClick={() => void submit()}>{sending ? '发送中…' : '提交反馈'}</button></div></Modal>;
}

function Modal({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  return <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><div className="modal-card" role="dialog" aria-modal="true">{children}</div></div>;
}
