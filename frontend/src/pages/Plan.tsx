// Training plan: the week as the staff writes it (free text, read into drills), the plan against
// what OpenField measured, the season counted and the club's drill library.
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError, clubPath, download, useApi } from '../api';
import { day, getLang, num, t, weekday } from '../i18n';
import { Icon, ICONS, Seg, State } from '../components/ui';

type Kind = 'training' | 'recovery' | 'match' | 'rest' | 'other';
interface Block { part: string; text: string; title: string; kind: string; fmt: string; area: string; series: number | null;
  rep_min: number | null; rest_min: number | null; minutes: number | null; hr_max: number | null }
interface FactBlock { title: string; part: string; planned_min: number | null; no_gps?: boolean;
  period: { id: number; name: string; minutes: number; players: number; m_min: number | null; hsr_min: number | null; ad_min: number | null } | null }
interface Fact { session: { id: number; name: string; md: string }; minutes: number | null; planned_minutes: number | null;
  team: { dist: number; hsr: number; ad: number; pl: number; players: number } | null; day: { team: { dist: number; hsr: number; ad: number; pl: number } | null;
    vs_match: { matches: number; need: number; ready: boolean; pct: number | null; target: number | null; in: number; players: number; md: string;
      verdict: 'in' | 'mostly_in' | 'off' | null; own_refs: number;
      off_players: { name: string; n: number | null; line: string; off: [string, number | null, 'above' | 'below'][] }[];
      by_line: Record<string, { players: number; in: number; pct: Record<string, number | null> }>;
      measures: Record<string, { pct: number | null; target: number | null; verdict: 'in' | 'above' | 'below' | null; in: number; above: number; below: number }> };
    vs_md: { md: string; sessions: number; need: number; ready: boolean; usual: Record<string, number> | null; change: number | null;
      verdict: 'usual' | 'higher' | 'lower' | 'mixed' | null; in?: number; judged?: number;
      measures: Record<string, { change: number | null; verdict: 'usual' | 'higher' | 'lower' | null }> };
    individual: { name: string; why: string }[]; keepers: { name: string }[]; played: { name: string; match_min: number }[] } | null;
  sessions?: { id: number; name: string; players: number; type: string; start: string }[];
  load: string | null; verdict: 'as_planned' | 'higher' | 'lower' | null; blocks: FactBlock[]; unplanned: { name: string; minutes: number }[] }
interface PlanT { id: number; date: string; start_time: string | null; place: string; kind: Kind; md_code: string; stage: string; load: string;
  focus: string; tasks: string; text: string; notes: string; player_note: string; show_players: boolean; blocks: Block[];
  planned_minutes: number | null; session_id?: number | null; fact?: Fact | null }
interface Week { from: string; to: string; plans: PlanT[]; can_edit: boolean }

const KINDS: Kind[] = ['training', 'recovery', 'match', 'rest', 'other'];
const STAGES = ['', 'preparatory', 'special', 'competitive', 'transition'];
const LOADS = ['', 'recovery', 'low', 'medium', 'high', 'max'];
const KIND_COLOR: Record<Kind, string> = { training: 'var(--blue)', recovery: 'var(--green)', match: 'var(--accent)', rest: 'var(--faint)', other: 'var(--muted)' };
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const monday = (s: string) => { const d = new Date(`${s}T12:00:00`); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return iso(d); };
const addDays = (s: string, n: number) => { const d = new Date(`${s}T12:00:00`); d.setDate(d.getDate() + n); return iso(d); };

export default function Plan() {
  const [tab, setTab] = useState<'week' | 'month' | 'season' | 'library'>(() => { try { return (localStorage.getItem('fdc.plan.view') as 'week' | 'month') || 'week'; } catch { return 'week'; } });
  const pick = (v: typeof tab) => { setTab(v); try { if (v === 'week' || v === 'month') localStorage.setItem('fdc.plan.view', v); } catch { /* private mode */ } };
  return (
    <>
      <header className="top"><span>{t('nav_plan')}</span><span className="grow" />
        <Seg label={t('nav_plan')} value={tab} onChange={pick}
          options={[{ value: 'week', label: t('pl_week') }, { value: 'month', label: t('pl_month_view') }, { value: 'season', label: t('pl_season') }, { value: 'library', label: t('pl_library') }]} />
      </header>
      <div className="page">
        {tab === 'week' && <WeekView />}
        {tab === 'month' && <MonthView />}
        {tab === 'season' && <SeasonView />}
        {tab === 'library' && <LibraryView />}
      </div>
    </>
  );
}

function WeekView() {
  const [start, setStart] = useState(() => monday(iso(new Date())));
  const [sel, setSel] = useState<string | null>(null);
  const [msg, setMsg] = useState('');
  const q = useApi<Week>(clubPath(`plans/?from=${start}&to=${addDays(start, 6)}`), [start]);
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
  const byDate = new Map((q.data?.plans || []).map((p) => [p.date, p]));
  useEffect(() => { setSel(null); setMsg(''); }, [start]);
  const copyPrev = () => api<{ copied: number }>(clubPath('plans/copy-week/'), { method: 'POST', body: JSON.stringify({ from: addDays(start, -7), to: start }) })
    .then((r) => { setMsg(t('pl_copied', { n: r.copied })); q.reload(); }).catch((e: ApiError) => setMsg(e.detail));
  return (
    <>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1>{t('pl_title')}</h1>
        <div className="row">
          <button className="pill" onClick={() => setStart(addDays(start, -7))} aria-label={t('previous')}><Icon d={ICONS.left} /></button>
          <b style={{ fontWeight: 500, minWidth: 150, textAlign: 'center' }}>{day(start, { day: 'numeric', month: 'short' })} — {day(addDays(start, 6), { day: 'numeric', month: 'short', year: 'numeric' })}</b>
          <button className="pill" onClick={() => setStart(addDays(start, 7))} aria-label={t('next')}><Icon d={ICONS.right} /></button>
          <button className="pill" onClick={() => setStart(monday(iso(new Date())))}>{t('pl_this_week')}</button>
          {q.data?.can_edit && <button className="pill" onClick={copyPrev} title={t('pl_copy_hint')}>{t('pl_copy')}</button>}
        </div>
      </div>
      {msg && <div className="small muted" role="status">{msg}</div>}
      <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
        <div className="grid" style={{ '--min': '150px', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))' } as React.CSSProperties}>
          {days.map((d) => {
            const p = byDate.get(d);
            const active = sel === d;
            return (
              <button key={d} type="button" className="card plan-day" aria-pressed={active} onClick={() => setSel(active ? null : d)}
                style={{ textAlign: 'left', cursor: 'pointer', gap: 8, padding: 12, borderColor: active ? 'var(--accent)' : undefined, minHeight: 150 }}>
                <span className="row" style={{ justifyContent: 'space-between', width: '100%' }}>
                  <b style={{ fontWeight: 600 }}>{weekday(d)} {day(d)}</b>
                  {p?.md_code && <span className="tag" style={{ background: 'rgba(var(--fg-rgb),0.08)' }}>{p.md_code}</span>}
                </span>
                {p ? (
                  <>
                    <span className="row small" style={{ gap: 6 }}>
                      <span className="dot" style={{ background: KIND_COLOR[p.kind] }} />{t(`pk_${p.kind}` as never)}
                      {p.start_time && <span className="muted">· {p.start_time}</span>}
                    </span>
                    <span className="small muted" style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                      {p.blocks.slice(0, 5).map((b, i) => <span key={i} style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{b.title || b.text}{b.minutes ? ` · ${num(b.minutes)}′` : ''}</span>)}
                      {p.blocks.length > 5 && <span className="faint">+{p.blocks.length - 5}</span>}
                    </span>
                    <span className="row small" style={{ marginTop: 'auto', gap: 6 }}>
                      {p.planned_minutes ? <span>{p.planned_minutes}′</span> : null}
                      {p.load && <span className="muted">· {t(`ld_${p.load}` as never)}</span>}
                      {p.session_id && <span className="badge" style={{ marginLeft: 'auto', background: 'rgba(74,222,128,0.12)', color: 'var(--green)' }}>{t('pl_fact')}</span>}
                    </span>
                  </>
                ) : <span className="small faint">{q.data?.can_edit ? `+ ${t('pl_add')}` : t('pl_empty')}</span>}
              </button>
            );
          })}
        </div>
        {sel && <Editor key={sel + (byDate.get(sel)?.id ?? 'new')} date={sel} plan={byDate.get(sel)} canEdit={!!q.data?.can_edit}
          onSaved={() => q.reload()} onDeleted={() => { setSel(null); q.reload(); }} />}
      </State>
    </>
  );
}

const firstOfMonth = (s: string) => `${s.slice(0, 7)}-01`;
const addMonths = (s: string, n: number) => { const d = new Date(`${s.slice(0, 7)}-01T12:00:00`); d.setMonth(d.getMonth() + n); return iso(d); };

/** A month as a calendar: to look back at what the team did (July: click the 7th, the 15th…). */
function MonthView() {
  const [month, setMonth] = useState(() => firstOfMonth(iso(new Date())));
  const [sel, setSel] = useState<string | null>(null);
  const gridStart = monday(month);
  const last = addDays(addMonths(month, 1), -1);
  const gridEnd = addDays(monday(last), 6);
  const weeks = Math.round((new Date(`${gridEnd}T12:00:00`).getTime() - new Date(`${gridStart}T12:00:00`).getTime()) / 86400000 + 1) / 7;
  const q = useApi<Week>(clubPath(`plans/?from=${gridStart}&to=${gridEnd}`), [gridStart, gridEnd]);
  const sessions = useApi<{ date: string; md: string; type: string; name: string }[]>(clubPath(`sessions/?from=${gridStart}&to=${gridEnd}`), [gridStart, gridEnd]);
  const byDate = new Map((q.data?.plans || []).map((p) => [p.date, p]));
  const recorded = new Map<string, { md: string; match: boolean; n: number }>();
  (sessions.data || []).forEach((x) => {
    const r = recorded.get(x.date) || { md: '', match: false, n: 0 };
    recorded.set(x.date, { md: r.md || x.md, match: r.match || x.type === 'match', n: r.n + 1 });
  });
  useEffect(() => setSel(null), [month]);
  const today = iso(new Date());
  const year = Number(month.slice(0, 4));
  const monthNames = Array.from({ length: 12 }, (_, i) => day(`2026-${String(i + 1).padStart(2, '0')}-15`, { month: 'long' }));
  return (
    <>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ textTransform: 'capitalize' }}>{monthNames[Number(month.slice(5, 7)) - 1]} {year}</h1>
        <div className="row">
          <button className="pill" onClick={() => setMonth(addMonths(month, -1))} aria-label={t('previous')}><Icon d={ICONS.left} /></button>
          <select className="input" aria-label={t('pl_month')} value={month.slice(5, 7)} onChange={(e) => setMonth(`${year}-${e.target.value}-01`)}>
            {monthNames.map((n, i) => <option key={i} value={String(i + 1).padStart(2, '0')}>{n}</option>)}</select>
          <select className="input" aria-label={t('pl_year')} value={year} onChange={(e) => setMonth(`${e.target.value}-${month.slice(5, 7)}-01`)}>
            {Array.from({ length: 6 }, (_, i) => new Date().getFullYear() - 4 + i).map((y) => <option key={y} value={y}>{y}</option>)}</select>
          <button className="pill" onClick={() => setMonth(addMonths(month, 1))} aria-label={t('next')}><Icon d={ICONS.right} /></button>
          <button className="pill" onClick={() => setMonth(firstOfMonth(today))}>{t('pl_this_month')}</button>
          <ExcelButton from={month} to={last} label={t('pl_xlsx_month')} />
        </div>
      </div>
      <div className="row small muted" style={{ gap: 14 }}>
        {(['training', 'recovery', 'match', 'rest'] as Kind[]).map((k) => <span key={k} className="row" style={{ gap: 6 }}><span className="dot" style={{ background: KIND_COLOR[k] }} />{t(`pk_${k}` as never)}</span>)}
        <span className="row" style={{ gap: 6 }}><span className="dot" style={{ background: 'transparent', border: '1px dashed var(--muted)' }} />{t('pl_only_recorded')}</span>
      </div>
      <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
        <div className="cal">
          {Array.from({ length: 7 }, (_, i) => <div key={i} className="cal-head small muted">{weekday(addDays(gridStart, i))}</div>)}
          {Array.from({ length: weeks * 7 }, (_, i) => {
            const d = addDays(gridStart, i);
            const p = byDate.get(d);
            const r = recorded.get(d);
            const out = d.slice(0, 7) !== month.slice(0, 7);
            const kind: Kind | null = p ? p.kind : r ? (r.match ? 'match' : null) : null;
            return (
              <button key={d} type="button" className={`cal-day${out ? ' out' : ''}${d === today ? ' today' : ''}`} aria-pressed={sel === d}
                onClick={() => setSel(sel === d ? null : d)} aria-label={day(d, { day: 'numeric', month: 'long' })}>
                <span className="row" style={{ justifyContent: 'space-between', width: '100%', flexWrap: 'nowrap' }}>
                  <b className="num" style={{ fontWeight: 600 }}>{Number(d.slice(8))}</b>
                  {(p?.md_code || r?.md) && <span className="tag" style={{ background: 'rgba(var(--fg-rgb),0.08)' }}>{p?.md_code || r?.md}</span>}
                </span>
                {p ? (() => {
                  // the main part says what the day was; the warm-up doesn't
                  const main = p.blocks.filter((b) => b.part === 'main');
                  const head = main.length ? main : p.blocks;
                  return <>
                    <span className="row small" style={{ gap: 5, flexWrap: 'nowrap' }}><span className="dot" style={{ background: KIND_COLOR[p.kind] }} />
                      <span className="ellipsis">{head[0]?.title || p.focus || t(`pk_${p.kind}` as never)}</span></span>
                    {head.length > 1 && <span className="small faint ellipsis">{head.slice(1, 3).map((b) => b.title).join(', ')}{head.length > 3 ? '…' : ''}</span>}
                    <span className="row small" style={{ marginTop: 'auto', gap: 6, flexWrap: 'nowrap' }}>
                      {p.planned_minutes ? <span className="muted">{p.planned_minutes}′</span> : null}
                      {(p.session_id || r) && <span className="dot" title={t('pl_fact')} style={{ background: 'var(--green)', marginLeft: 'auto' }} />}
                    </span>
                  </>;
                })() : r ? (
                  <span className="row small muted" style={{ gap: 5 }}><span className="dot" style={{ background: kind ? KIND_COLOR[kind] : 'transparent', border: kind ? undefined : '1px dashed var(--muted)' }} />
                    {r.match ? t('pk_match') : t('pl_recorded_n', { n: r.n })}</span>
                ) : null}
              </button>
            );
          })}
        </div>
        {sel && <Editor key={sel + (byDate.get(sel)?.id ?? 'new')} date={sel} plan={byDate.get(sel)} canEdit={!!q.data?.can_edit}
          onSaved={() => q.reload()} onDeleted={() => { setSel(null); q.reload(); }} />}
      </State>
    </>
  );
}

function Editor({ date, plan, canEdit, onSaved, onDeleted }: { date: string; plan?: PlanT; canEdit: boolean; onSaved: () => void; onDeleted: () => void }) {
  const detail = useApi<PlanT>(plan ? clubPath(`plans/${plan.id}/`) : null, [plan?.id]);
  const base: Partial<PlanT> = plan || { date, kind: 'training', start_time: null, place: '', md_code: '', stage: '', load: '', focus: '', tasks: '', text: '', notes: '', player_note: '', show_players: true };
  const [f, setF] = useState<Partial<PlanT>>(base);
  const [preview, setPreview] = useState<{ blocks: Block[]; minutes: number | null } | null>(null);
  const [err, setErr] = useState('');
  const [saved, setSaved] = useState(false);
  const set = (k: keyof PlanT, v: unknown) => { setSaved(false); setF((x) => ({ ...x, [k]: v })); };
  useEffect(() => {
    const text = f.text || '';
    if (!text.trim()) { setPreview(null); return; }
    const h = window.setTimeout(() => {
      api<{ blocks: Block[]; minutes: number | null }>(clubPath('plans/parse/'), { method: 'POST', body: JSON.stringify({ text }) })
        .then(setPreview).catch(() => setPreview(null));
    }, 350);
    return () => window.clearTimeout(h);
  }, [f.text]);
  const save = () => {
    setErr('');
    const body = JSON.stringify({ ...f, start_time: f.start_time || null, date });
    (plan ? api<PlanT>(clubPath(`plans/${plan.id}/`), { method: 'PUT', body }) : api<PlanT>(clubPath('plans/'), { method: 'POST', body }))
      .then((r) => { setSaved(true); detail.setData(r); onSaved(); }).catch((e: ApiError) => setErr(e.detail));
  };
  const remove = () => plan && window.setTimeout(() => {
    if (window.confirm(t('pl_delete_q'))) api(clubPath(`plans/${plan.id}/`), { method: 'DELETE' }).then(onDeleted).catch((e: ApiError) => setErr(e.detail));
  });
  const ro = !canEdit;
  const fact = detail.data?.fact;
  return (
    <section className="card" style={{ gap: 14 }}>
      <div className="head"><h2>{weekday(date)}, {day(date, { day: 'numeric', month: 'long', year: 'numeric' })}</h2>
        {saved && <span className="small" style={{ color: 'var(--green)' }}>{t('saved')}</span>}
        {ro && <span className="small muted">{t('pl_read_only')}</span>}</div>
      <div className="row" style={{ gap: 10, alignItems: 'flex-end' }}>
        <Field label={t('pl_kind')}><select className="input" disabled={ro} value={f.kind} onChange={(e) => set('kind', e.target.value)}>
          {KINDS.map((k) => <option key={k} value={k}>{t(`pk_${k}` as never)}</option>)}</select></Field>
        <Field label={t('pl_time')}><input className="input" type="time" disabled={ro} value={f.start_time || ''} onChange={(e) => set('start_time', e.target.value)} /></Field>
        <Field label={t('pl_md')}><input className="input" disabled={ro} style={{ width: 96 }} value={f.md_code || ''} placeholder="MD-3" list="md-codes" onChange={(e) => set('md_code', e.target.value)} /></Field>
        <datalist id="md-codes">{['MD-5', 'MD-4', 'MD-3', 'MD-2', 'MD-1', 'MD', 'MD+1', 'MD+2'].map((m) => <option key={m} value={m} />)}</datalist>
        <Field label={t('pl_place')}><input className="input" disabled={ro} value={f.place || ''} onChange={(e) => set('place', e.target.value)} /></Field>
        <Field label={t('pl_stage')}><select className="input" disabled={ro} value={f.stage || ''} onChange={(e) => set('stage', e.target.value)}>
          {STAGES.map((k) => <option key={k} value={k}>{k ? t(`st_${k}` as never) : '—'}</option>)}</select></Field>
        <Field label={t('pl_load')}><select className="input" disabled={ro} value={f.load || ''} onChange={(e) => set('load', e.target.value)}>
          {LOADS.map((k) => <option key={k} value={k}>{k ? t(`ld_${k}` as never) : '—'}</option>)}</select></Field>
        <Field label={t('pl_focus')}><input className="input" disabled={ro} value={f.focus || ''} placeholder={t('pl_focus_ph')} onChange={(e) => set('focus', e.target.value)} /></Field>
      </div>
      <Field label={t('pl_tasks')}><textarea className="input" disabled={ro} rows={2} value={f.tasks || ''} placeholder={t('pl_tasks_ph')} onChange={(e) => set('tasks', e.target.value)} /></Field>
      <div className="plan-edit" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 14 }}>
        <Field label={t('pl_text')}><textarea className="input" disabled={ro} rows={10} value={f.text || ''} placeholder={t('pl_placeholder')} onChange={(e) => set('text', e.target.value)} /></Field>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
          <span className="small muted">{t('pl_understood')}{preview?.minutes ? ` · ${num(preview.minutes)} ${t('minutes_short')}` : ''}</span>
          {preview?.blocks.length ? <Blocks blocks={preview.blocks} /> : <span className="small faint">{t('pl_understood_hint')}</span>}
        </div>
      </div>
      <div className="row" style={{ gap: 10, alignItems: 'flex-end' }}>
        <Field label={t('pl_notes')} grow><input className="input" disabled={ro} value={f.notes || ''} placeholder={t('pl_notes_ph')} onChange={(e) => set('notes', e.target.value)} /></Field>
        <Field label={t('pl_player_note')} grow><input className="input" disabled={ro} value={f.player_note || ''} placeholder={t('pl_player_note_ph')} onChange={(e) => set('player_note', e.target.value)} /></Field>
        <label className="row small" style={{ gap: 6, paddingBottom: 10 }}><input type="checkbox" disabled={ro} checked={f.show_players !== false} onChange={(e) => set('show_players', e.target.checked)} />{t('pl_show_players')}</label>
      </div>
      {err && <div role="alert" style={{ color: 'var(--red)' }}>{err}</div>}
      {canEdit && <div className="row">
        <button className="btn" onClick={save}>{t('save')}</button>
        {plan && <button className="pill" onClick={remove}>{t('delete')}</button>}
      </div>}
      {plan && <FactView fact={fact} loading={detail.loading} planLoad={f.load || ''} />}
    </section>
  );
}

function Field({ label, children, grow }: { label: string; children: React.ReactNode; grow?: boolean }) {
  return <label style={{ display: 'flex', flexDirection: 'column', gap: 4, flex: grow ? 1 : undefined, minWidth: grow ? 200 : undefined }}><span className="small muted">{label}</span>{children}</label>;
}

function Blocks({ blocks }: { blocks: Block[] }) {
  return (
    <div className="scroll"><table>
      <thead><tr><th>{t('pl_part')}</th><th>{t('pl_drill')}</th><th>{t('pl_format')}</th><th>{t('pl_area')}</th><th style={{ textAlign: 'right' }}>{t('pl_series')}</th><th style={{ textAlign: 'right' }}>{t('minutes_short')}</th><th style={{ textAlign: 'right' }}>{t('pl_hr')}</th></tr></thead>
      <tbody>{blocks.map((b, i) => (
        <tr key={i}>
          <td className="small muted">{t(`pp_${b.part}` as never)}</td>
          <td style={{ whiteSpace: 'normal' }}>{b.title || b.text}{b.kind && <span className="small faint"> · {t(`bk_${b.kind}` as never)}</span>}</td>
          <td>{b.fmt || '—'}</td><td>{b.area || '—'}</td>
          <td style={{ textAlign: 'right' }}>{b.series ? `${b.series}${b.rep_min ? `×${num(b.rep_min)}′` : ''}${b.rest_min ? ` / ${num(b.rest_min)}′` : ''}` : '—'}</td>
          <td style={{ textAlign: 'right' }}>{b.minutes ? num(b.minutes) : '—'}</td>
          <td style={{ textAlign: 'right' }}>{b.hr_max ? `≤${b.hr_max}` : '—'}</td>
        </tr>))}</tbody>
    </table></div>
  );
}

function FactView({ fact, loading, planLoad }: { fact?: Fact | null; loading: boolean; planLoad: string }) {
  if (loading && fact === undefined) return null;
  if (!fact) return <div className="small faint" style={{ borderTop: '1px solid var(--line-soft)', paddingTop: 12 }}>{t('pl_no_fact')}</div>;
  const verdictColor = fact.verdict === 'as_planned' ? 'var(--green)' : fact.verdict ? 'var(--amber)' : 'var(--muted)';
  return (
    <div style={{ borderTop: '1px solid var(--line-soft)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div className="head"><h2>{t('pl_vs_fact')}</h2>
        <Link to={`/sessions/${fact.session.id}`} className="small">{fact.session.name || t('pl_open_session')} →</Link></div>
      <div className="grid" style={{ '--min': '180px' } as React.CSSProperties}>
        <div className="card" style={{ padding: 12, gap: 4 }}><span className="small muted">{t('pl_duration')}</span>
          <b style={{ fontSize: 20 }}>{fact.minutes ?? '—'}′</b><span className="small muted">{t('pl_planned')}: {fact.planned_minutes ?? '—'}′</span></div>
        <div className="card" style={{ padding: 12, gap: 4 }}><span className="small muted">{t('pl_load_real')}</span>
          <b style={{ fontSize: 20, color: verdictColor }}>{fact.load ? t(`ld_${fact.load}` as never) : '—'}</b>
          <span className="small muted">{planLoad ? `${t('pl_planned')}: ${t(`ld_${planLoad}` as never)}` : t('pl_no_planned_load')}{fact.verdict ? ` · ${t(`pv_${fact.verdict}` as never)}` : ''}</span></div>
        <MatchTile fact={fact} />
        <MdTile fact={fact} />
      </div>
      <Measures fact={fact} />
      <Players fact={fact} />
      {fact.blocks.length > 0 && (
        <div className="scroll"><table>
          <thead><tr><th>{t('pl_drill')}</th><th style={{ textAlign: 'right' }}>{t('pl_planned')}</th><th>{t('pl_in_openfield')}</th>
            <th style={{ textAlign: 'right' }}>{t('pl_actual')}</th><th style={{ textAlign: 'right' }}>{t('pl_players')}</th>
            <th style={{ textAlign: 'right' }}>{t('pl_mmin')}</th><th style={{ textAlign: 'right' }}>HSR {t('pl_per_min')}</th><th style={{ textAlign: 'right' }}>{t('pl_ad_min')}</th></tr></thead>
          <tbody>{fact.blocks.map((b, i) => (
            <tr key={i}>
              <td style={{ whiteSpace: 'normal' }}>{b.title}</td>
              <td style={{ textAlign: 'right' }}>{b.planned_min ? `${num(b.planned_min)}′` : '—'}</td>
              <td className={b.period ? '' : 'faint'}>{b.period ? b.period.name : b.no_gps ? t('pl_no_gps') : t('pl_not_found')}</td>
              <td style={{ textAlign: 'right' }}>{b.period ? `${b.period.minutes}′` : ''}</td>
              <td style={{ textAlign: 'right' }}>{b.period?.players ?? ''}</td>
              <td style={{ textAlign: 'right' }}>{b.period ? num(b.period.m_min) : ''}</td>
              <td style={{ textAlign: 'right' }}>{b.period ? num(b.period.hsr_min, 1) : ''}</td>
              <td style={{ textAlign: 'right' }}>{b.period ? num(b.period.ad_min, 2) : ''}</td>
            </tr>))}</tbody>
        </table></div>
      )}
      {fact.unplanned.length > 0 && <span className="small muted">{t('pl_unplanned')}: {fact.unplanned.map((u) => `${u.name} (${u.minutes}′)`).join(', ')}</span>}
    </div>
  );
}

const VERDICT_COLOR: Record<string, string> = { in: 'var(--green)', mostly_in: 'var(--green)', usual: 'var(--green)', above: 'var(--amber)',
  higher: 'var(--amber)', below: 'var(--blue)', lower: 'var(--blue)', mixed: 'var(--amber)', off: 'var(--amber)' };
const MEASURES = ['dist', 'hsr', 'spr', 'ad'] as const;
const signed = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v}%`);

function MatchTile({ fact }: { fact: Fact }) {
  const m = fact.day?.vs_match;
  return (
    <div className="card" style={{ padding: 12, gap: 4 }}><span className="small muted">{t('pl_vs_match')}</span>
      {m?.ready && m.players ? <>
        <b style={{ fontSize: 20, color: m.verdict ? VERDICT_COLOR[m.verdict] : undefined }}>{t('pl_players_in', { n: m.in, of: m.players })}</b>
        <span className="small muted">{m.off_players.length ? t('pl_players_off', { n: m.off_players.length }) : t('pl_all_in')}</span>
      </> : m?.ready ? <><b style={{ fontSize: 20 }}>—</b><span className="small muted">{t('pl_no_target')}</span></> : <>
        <b style={{ fontSize: 20 }} className="faint">—</b>
        <span className="small muted">{t('pl_collect_match', { n: m?.matches ?? 0, need: m?.need ?? 4 })}</span>
      </>}
    </div>
  );
}

function MdTile({ fact }: { fact: Fact }) {
  const d = fact.day?.vs_md;
  if (!d?.md) return <div className="card" style={{ padding: 12, gap: 4 }}><span className="small muted">{t('pl_vs_md_none')}</span><b style={{ fontSize: 20 }}>—</b></div>;
  return (
    <div className="card" style={{ padding: 12, gap: 4 }}><span className="small muted">{t('pl_vs_md', { md: d.md })}</span>
      {d.ready ? <>
        <b style={{ fontSize: 20, color: d.verdict ? VERDICT_COLOR[d.verdict] : undefined }}>{t(`mv_${d.verdict}` as never)}</b>
        <span className="small muted">{t('pl_usual_of', { n: d.in ?? 0, of: d.judged ?? 0, s: d.sessions })}</span>
      </> : <>
        <b style={{ fontSize: 20 }} className="faint">—</b>
        <span className="small muted">{t('pl_collect_md', { md: d.md, n: d.sessions, need: d.need })}</span>
      </>}
    </div>
  );
}

/** The four measures: % of a match against the day's target, and against the usual same day. */
function Measures({ fact }: { fact: Fact }) {
  const m = fact.day?.vs_match, d = fact.day?.vs_md;
  if (!m || !fact.day) return null;
  const team = (fact.day.team || {}) as Record<string, number>;   // a day with nothing measured (one player, no GPS) has no team row
  return (
    <div className="scroll"><table>
      <thead><tr><th>{t('pl_measure')}</th><th style={{ textAlign: 'right' }}>{t('pl_typical')}</th>
        <th style={{ textAlign: 'right' }}>{t('pl_of_own_match')}</th><th style={{ textAlign: 'right' }}>{t('pl_target_col', { md: m.md || d?.md || '' })}</th><th>{t('pl_result')}</th>
        <th style={{ textAlign: 'right' }}>{t('pl_players_corridor')}</th>
        <th style={{ textAlign: 'right' }}>{t('pl_vs_md', { md: d?.md || '' })}</th></tr></thead>
      <tbody>{MEASURES.map((k) => {
        const x = m.measures[k], y = d?.measures?.[k];
        return (
          <tr key={k}>
            <td>{t(`mm_${k}` as never)}</td>
            <td style={{ textAlign: 'right' }}>{num(team[k])}{k === 'ad' ? '' : ' м'}</td>
            <td style={{ textAlign: 'right' }} className={m.ready ? '' : 'faint'}>{x?.pct != null ? `${m.ready ? '' : '~'}${x.pct}%` : '—'}</td>
            <td style={{ textAlign: 'right' }}>{x?.target ? `${x.target}% ±10` : '—'}</td>
            <td style={{ color: x?.verdict ? VERDICT_COLOR[x.verdict] : undefined }}>{x?.verdict ? t(`tv_${x.verdict}` as never) : m.ready ? '—' : t('pl_collecting')}</td>
            <td style={{ textAlign: 'right' }} className="small">{m.ready && x?.target ? <>{x.in}/{m.players}{x.below ? <span style={{ color: 'var(--blue)' }}> · {x.below}↓</span> : null}{x.above ? <span style={{ color: 'var(--amber)' }}> · {x.above}↑</span> : null}</> : '—'}</td>
            <td style={{ textAlign: 'right', color: y?.verdict ? VERDICT_COLOR[y.verdict] : undefined }} className={d?.ready ? '' : 'faint'}>
              {y?.change != null ? `${d?.ready ? '' : '~'}${signed(y.change)}` : '—'}</td>
          </tr>
        );
      })}</tbody>
    </table></div>
  );
}

/** Who is off and why; lines; who was not judged (individual work, keepers, those who played the match). */
function Players({ fact }: { fact: Fact }) {
  const day = fact.day;
  if (!day) return null;
  const m = day.vs_match;
  const arrow = { above: '↑', below: '↓' } as const;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {m.ready && Object.keys(m.by_line).length > 0 && (
        <div className="row" style={{ gap: 8 }}><span className="small muted">{t('pl_by_line')}:</span>
          {Object.entries(m.by_line).map(([ln, x]) => (
            <span key={ln} className="badge" style={{ background: 'rgba(var(--fg-rgb),0.07)' }}>{t(`ln_${ln}` as never)} · {t('pl_in_of_short', { n: x.in, of: x.players })}
              <span className="faint"> · HSR {x.pct.hsr ?? '—'}%</span></span>))}
        </div>)}
      {m.ready && m.off_players.length > 0 && (
        <div className="small" style={{ lineHeight: 1.6 }}><span className="muted">{t('pl_off_list')}: </span>
          {m.off_players.map((p, i) => (
            <span key={i}>{i ? '; ' : ''}<b style={{ fontWeight: 500 }}>{p.name}</b> {p.off.map(([k, pct, v]) => (
              <span key={k} style={{ color: VERDICT_COLOR[v] }}>{t(`ms_${k}` as never)} {pct}%{arrow[v]} </span>))}</span>))}
        </div>)}
      {day.individual.length > 0 && <span className="small muted">{t('pl_individual')}: {day.individual.map((r) => r.name).join(', ')}</span>}
      {day.played.length > 0 && <span className="small muted">{t('pl_played')}: {day.played.map((r) => `${r.name} ${r.match_min}′`).join(', ')}</span>}
      {day.keepers.length > 0 && <span className="small muted">{t('pl_keepers_apart')}: {day.keepers.map((r) => r.name).join(', ')}</span>}
      {m.ready && m.own_refs < m.players && <span className="small faint">{t('pl_refs_note', { n: m.players - m.own_refs })}</span>}
      {fact.sessions && fact.sessions.length > 1 && <span className="small faint">{t('pl_day_records')}: {fact.sessions.map((s) =>
        `${new Date(s.start).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })} ${s.name} (${s.players})`).join(' · ')}</span>}
    </div>
  );
}

interface Season { from: string; to: string; plans: number; trainings: number; matches: number; rest: number; with_fact: number;
  by_load: Record<string, number>; by_stage: Record<string, number>; by_focus: Record<string, number>; minutes_by_drill: Record<string, number>;
  by_month: Record<string, Record<string, number>> }

/** The plan of a period with what OpenField measured, as an Excel workbook (days, drills, months). */
function ExcelButton({ from, to, label }: { from: string; to: string; label: string }) {
  const [busy, setBusy] = useState(false);
  return (
    <button className="pill" disabled={busy} title={t('pl_xlsx_hint')} onClick={() => {
      setBusy(true);
      download(clubPath(`plans/export.xlsx?from=${from}&to=${to}&lang=${getLang()}`), `plan-${from}-${to}.xlsx`)
        .catch(() => alert(t('download_failed'))).finally(() => setBusy(false));
    }}>{busy ? t('pl_xlsx_busy') : label}</button>
  );
}

function SeasonView() {
  const q = useApi<Season>(clubPath('plans/season/'));
  const s = q.data;
  const chips = (obj: Record<string, number>, prefix?: string) => Object.entries(obj).length
    ? Object.entries(obj).map(([k, v]) => <span key={k} className="badge" style={{ background: 'rgba(var(--fg-rgb),0.07)' }}>{prefix ? t(`${prefix}${k}` as never) : k} · {v}</span>)
    : <span className="small faint">—</span>;
  const maxMin = Math.max(1, ...Object.values(s?.minutes_by_drill || {}));
  return (
    <State loading={q.loading} error={q.error} empty={!!s && !s.plans} onRetry={q.reload}>
      {s && <>
        <div className="row" style={{ justifyContent: 'space-between' }}><h1>{t('pl_season_title')}</h1>
          <ExcelButton from={s.from > addDays(s.to, -365) ? s.from : addDays(s.to, -365)} to={s.to} label={t('pl_xlsx_season')} /></div>
        <span className="small muted" style={{ marginTop: -8 }}>{day(s.from, { day: 'numeric', month: 'long', year: 'numeric' })} — {day(s.to, { day: 'numeric', month: 'long', year: 'numeric' })}</span>
        <div className="grid" style={{ '--min': '160px' } as React.CSSProperties}>
          {[[t('pl_s_trainings'), s.trainings], [t('pl_s_matches'), s.matches], [t('pl_s_rest'), s.rest], [t('pl_s_with_fact'), `${s.with_fact} / ${s.trainings}`]].map(([l, v]) => (
            <div key={l as string} className="card" style={{ padding: 14, gap: 4 }}><span className="small muted">{l}</span><b style={{ fontSize: 26 }}>{v}</b></div>
          ))}
        </div>
        <section className="card"><h2>{t('pl_load')}</h2><div className="row">{chips(s.by_load, 'ld_')}</div>
          <h2>{t('pl_stage')}</h2><div className="row">{chips(s.by_stage, 'st_')}</div>
          <h2>{t('pl_focus')}</h2><div className="row">{chips(s.by_focus)}</div></section>
        <section className="card"><h2>{t('pl_minutes_by_drill')}</h2>
          {Object.entries(s.minutes_by_drill).map(([k, v]) => (
            <div key={k} className="row" style={{ flexWrap: 'nowrap' }}>
              <span className="small" style={{ width: 160, flexShrink: 0 }}>{t(`bk_${k}` as never)}</span>
              <span style={{ height: 10, borderRadius: 5, background: 'var(--accent)', width: `${(v / maxMin) * 60}%`, minWidth: 4 }} />
              <span className="small num">{num(v)} {t('minutes_short')}</span>
            </div>))}
        </section>
        <section className="card"><h2>{t('pl_by_month')}</h2>
          <div className="scroll"><table><thead><tr><th>{t('pl_month')}</th>{KINDS.map((k) => <th key={k} style={{ textAlign: 'right' }}>{t(`pk_${k}` as never)}</th>)}</tr></thead>
            <tbody>{Object.entries(s.by_month).map(([m, v]) => (
              <tr key={m}><td>{day(`${m}-01`, { month: 'long', year: 'numeric' })}</td>{KINDS.map((k) => <td key={k} style={{ textAlign: 'right' }}>{v[k] || '—'}</td>)}</tr>))}</tbody></table></div>
        </section>
      </>}
    </State>
  );
}

interface Drill { kind: string; fmt: string; area: string; title: string; count: number; planned_min: number | null; measured: number;
  m_min: number | null; hsr_min: number | null; ad_min: number | null; last: string | null }

function LibraryView() {
  const q = useApi<{ drills: Drill[] }>(clubPath('plans/library/'));
  const [kind, setKind] = useState('');
  const kinds = useMemo(() => Array.from(new Set((q.data?.drills || []).map((d) => d.kind))), [q.data]);
  const list = (q.data?.drills || []).filter((d) => !kind || d.kind === kind);
  return (
    <>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div><h1>{t('pl_library_title')}</h1><p className="small muted" style={{ margin: '4px 0 0', maxWidth: 720 }}>{t('pl_library_hint')}</p></div>
        <select className="input" value={kind} onChange={(e) => setKind(e.target.value)} aria-label={t('pl_kind')}>
          <option value="">{t('f_all')}</option>{kinds.map((k) => <option key={k} value={k}>{t(`bk_${k}` as never)}</option>)}</select>
      </div>
      <State loading={q.loading} error={q.error} empty={!!q.data && !list.length} onRetry={q.reload}>
        <section className="card"><div className="scroll"><table>
          <thead><tr><th>{t('pl_drill')}</th><th>{t('pl_kind')}</th><th>{t('pl_format')}</th><th>{t('pl_area')}</th>
            <th style={{ textAlign: 'right' }}>{t('pl_times')}</th><th style={{ textAlign: 'right' }}>{t('pl_planned')}</th>
            <th style={{ textAlign: 'right' }}>{t('pl_measured')}</th><th style={{ textAlign: 'right' }}>{t('pl_mmin')}</th>
            <th style={{ textAlign: 'right' }}>HSR {t('pl_per_min')}</th><th style={{ textAlign: 'right' }}>{t('pl_ad_min')}</th><th>{t('pl_last')}</th></tr></thead>
          <tbody>{list.map((d, i) => (
            <tr key={i}>
              <td style={{ whiteSpace: 'normal' }}><b style={{ fontWeight: 500 }}>{d.title || '—'}</b></td>
              <td className="small muted">{t(`bk_${d.kind}` as never)}</td><td>{d.fmt || '—'}</td><td>{d.area || '—'}</td>
              <td style={{ textAlign: 'right' }}>{d.count}</td><td style={{ textAlign: 'right' }}>{d.planned_min ? `${d.planned_min}′` : '—'}</td>
              <td style={{ textAlign: 'right' }}>{d.measured || '—'}</td>
              <td style={{ textAlign: 'right' }}><b style={{ fontWeight: 500 }}>{num(d.m_min)}</b></td>
              <td style={{ textAlign: 'right' }}>{num(d.hsr_min, 1)}</td><td style={{ textAlign: 'right' }}>{num(d.ad_min, 2)}</td>
              <td className="small muted">{d.last ? day(d.last) : '—'}</td>
            </tr>))}</tbody>
        </table></div></section>
      </State>
    </>
  );
}
