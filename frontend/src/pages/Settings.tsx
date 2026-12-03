import { useState } from 'react';
import { api, ApiError, auth, clubPath, MetricCol, MetricSetItem, useApi } from '../api';
import { num, setThresholds, t } from '../i18n';
import { CAT_COLOR, State } from '../components/ui';
import { LangSwitch, ThemeSwitch } from '../main';
import { VenuesCard } from '../components/Zones';

const MANAGERS = ['sports_scientist', 'analyst', 'club_admin'];

export default function Settings({ role }: { role: string }) {
  const me = useApi<{ email: string; full_name: string }>('me/');
  const sets = useApi<MetricSetItem[]>(clubPath('metric-sets/'));
  const presets = useApi<{ key: string; name: string; description: string; installed: boolean }[]>(clubPath('metric-sets/presets/'));
  const defs = useApi<(MetricCol & { enabled: boolean })[]>(clubPath('metrics/definitions/'));
  const [name, setName] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [draft, setDraft] = useState<{ name: string; keys: string[] } | null>(null);
  const canManage = MANAGERS.includes(role);
  const run = (p: Promise<unknown>) => p.then(() => { sets.reload(); presets.reload(); }).catch((e) => alertError(e));
  const alertError = (e: { detail?: string }) => window.setTimeout(() => setErr(e.detail || 'Error'));
  const [err, setErr] = useState('');
  const saveName = async () => {
    await api('me/', { method: 'PATCH', body: JSON.stringify({ full_name: name }) });
    setSaved(true); me.reload();
  };
  const toggle = (k: string) => setDraft((d) => d && ({ ...d, keys: d.keys.includes(k) ? d.keys.filter((x) => x !== k) : d.keys.length < 12 ? [...d.keys, k] : d.keys }));
  return (
    <>
      <header className="top"><span>{t('nav_settings')}</span></header>
      <div className="page" style={{ maxWidth: 960 }}>
        <h1>{t('settings_title')}</h1>
        <section className="card">
          <h2>{t('language')}</h2>
          <LangSwitch />
          <h2 style={{ marginTop: 8 }}>{t('theme')}</h2>
          <ThemeSwitch />
        </section>
        {canManage && <ThresholdsCard />}
        {canManage && <LogoCard />}
        <WearablesCard />
        <VenuesCard canEdit={canManage} />
        <section className="card">
          <h2>{t('profile')}</h2>
          <State loading={me.loading} error={me.error}>
            <span className="small muted">{me.data?.email} · {t('role')}: {role}</span>
            <div className="row">
              <label className="small muted" htmlFor="nm">{t('name')}</label>
              <input id="nm" className="input" value={name ?? me.data?.full_name ?? ''} onChange={(e) => { setName(e.target.value); setSaved(false); }} />
              <button className="btn" disabled={name == null} onClick={saveName}>{t('save')}</button>
              {saved && <span className="small" style={{ color: 'var(--green)' }}>{t('saved')}</span>}
            </div>
          </State>
        </section>
        <section className="card">
          <div className="head"><h2>{t('metric_sets')}</h2>
            <button className="pill" onClick={() => setDraft({ name: '', keys: [] })}>+ {t('new_set')}</button></div>
          {err && <div role="alert" style={{ color: 'var(--red)' }}>{err}</div>}
          <State loading={sets.loading} error={sets.error}>
            {[[t('club_sets'), (s: MetricSetItem) => s.is_club], [t('my_sets'), (s: MetricSetItem) => !s.is_club]].map(([label, fn]) => (
              <div key={label as string} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <span className="small muted">{label as string}</span>
                {(sets.data || []).filter(fn as (s: MetricSetItem) => boolean).map((s) => (
                  <div key={s.id} className="row" style={{ justifyContent: 'space-between', borderTop: '1px solid var(--line-soft)', paddingTop: 8 }}>
                    <span style={{ minWidth: 0 }}><b style={{ fontWeight: 500 }}>{s.name}</b>{s.is_default && <span className="small faint"> · {t('is_default')}</span>}
                      <span className="small muted" style={{ display: 'block' }}>{s.metrics.map((m) => m.short_label).join(' · ')}</span></span>
                    <span className="row">
                      {!s.is_default && (!s.is_club || canManage) && <button className="pill" onClick={() => run(api(clubPath(`metric-sets/${s.id}/make_default/`), { method: 'POST' }))}>{t('make_default')}</button>}
                      {(!s.is_club || canManage) && <button className="pill" onClick={() => run(api(clubPath(`metric-sets/${s.id}/`), { method: 'DELETE' }))}>{t('delete')}</button>}
                    </span>
                  </div>
                ))}
              </div>
            ))}
          </State>
          {draft && (
            <div className="card" style={{ background: '#121212' }}>
              <div className="row">
                <label className="small muted" htmlFor="sn">{t('set_name')}</label>
                <input id="sn" className="input grow" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
              </div>
              <span className="small muted">{t('choose_metrics')} · {draft.keys.length}/12</span>
              <div className="row" style={{ gap: 6 }}>
                {(defs.data || []).filter((d) => d.enabled).map((d) => (
                  <button key={d.key} className="pill" aria-pressed={draft.keys.includes(d.key)} onClick={() => toggle(d.key)}>
                    <span className="dot" style={{ background: CAT_COLOR[d.category] || '#a3a3a3', width: 6, height: 6 }} />{d.short_label || d.label}
                    {draft.keys.includes(d.key) && <span className="small faint">{draft.keys.indexOf(d.key) + 1}</span>}
                  </button>
                ))}
              </div>
              <div className="row">
                <button className="btn" disabled={!draft.name.trim() || !draft.keys.length} onClick={() => run(api(clubPath('metric-sets/'), {
                  method: 'POST', body: JSON.stringify({ name: draft.name.trim(), metric_keys: draft.keys, display: 'absolute', scope: 'personal' }) }).then(() => setDraft(null)))}>{t('create')}</button>
                <button className="pill" onClick={() => setDraft(null)}>{t('cancel')}</button>
              </div>
            </div>
          )}
        </section>
        {canManage && (
          <section className="card">
            <h2>{t('presets')}</h2>
            <State loading={presets.loading} error={presets.error}>
              {(presets.data || []).map((p) => (
                <div key={p.key} className="row" style={{ justifyContent: 'space-between', borderTop: '1px solid var(--line-soft)', paddingTop: 8 }}>
                  <span><b style={{ fontWeight: 500 }}>{p.name}</b><span className="small muted" style={{ display: 'block' }}>{p.description}</span></span>
                  {p.installed ? <span className="small faint">{t('installed')}</span>
                    : <button className="pill" onClick={() => run(api(clubPath('metric-sets/install_preset/'), { method: 'POST', body: JSON.stringify({ preset: p.key }) }))}>{t('install')}</button>}
                </div>
              ))}
            </State>
          </section>
        )}
      </div>
    </>
  );
}

function LogoCard() {
  const clubs = useApi<{ club_id: number; club_logo: string }[]>('clubs/');
  const [err, setErr] = useState('');
  const logo = clubs.data?.find((c) => c.club_id === auth.club())?.club_logo || '';
  const save = (data: string) => api(clubPath('logo/'), { method: data ? 'PUT' : 'DELETE', body: data ? JSON.stringify({ data }) : undefined })
    .then(() => window.location.reload()).catch((e: ApiError) => setErr(e.detail));
  const pick = (f: File | undefined) => {
    setErr('');
    if (!f) return;
    if (f.size > 400 * 1024) { setErr(t('logo_too_big')); return; }
    const r = new FileReader();
    r.onload = () => save(String(r.result));
    r.readAsDataURL(f);
  };
  return (
    <section className="card">
      <h2>{t('club_logo')}</h2>
      <div className="row" style={{ gap: 16 }}>
        <span style={{ width: 64, height: 64, borderRadius: 12, background: 'rgba(var(--fg-rgb),0.06)', display: 'grid', placeItems: 'center', overflow: 'hidden' }}>
          {logo && <img src={logo} alt={t('club_logo')} style={{ maxWidth: 56, maxHeight: 56 }} />}
        </span>
        <label className="pill" style={{ cursor: 'pointer' }}>{t('upload')}
          <input type="file" accept="image/png,image/jpeg" style={{ display: 'none' }} onChange={(e) => pick(e.target.files?.[0])} />
        </label>
        {logo && <button className="pill" onClick={() => save('')}>{t('remove')}</button>}
        <span className="small muted">{t('club_logo_hint')}</span>
      </div>
      {err && <div role="alert" style={{ color: 'var(--red)' }}>{err}</div>}
    </section>
  );
}

const TH_GROUPS = [
  ['th_group_status', ['reduce_above', 'hold_above', 'build_below', 'build_hsr_below', 'vmax_pct', 'vmax_days', 'no_session_days', 'returning_days']],
  ['th_group_match', ['md1_minutes', 'pct_green', 'pct_red']],
  ['th_group_corridor', ['corridor', 'md_corridor']],
] as const;
interface LoadSettings { values: Record<string, number>; defaults: Record<string, number>; limits: Record<string, { min: number; max: number; step: number }>; changed: string[];
  md_targets: Record<string, Record<string, number>>; md_targets_default: Record<string, Record<string, number>>; md_tolerance: number; min_history: number }
const MD_MEASURES = ['dist', 'hsr', 'spr', 'ad'];
// Where the starting targets come from (the pattern of the week, not their numbers)
const SOURCES: [string, string][] = [
  ['Martín-García et al. (2018). Quantification of a professional football team’s external load using a microcycle structure. J Strength Cond Res (FC Barcelona B)', 'https://researchonline.ljmu.ac.uk/id/eprint/9011/'],
  ['Akenhead et al. (2016). Examining the external training load of an English Premier League football team with special reference to acceleration. J Strength Cond Res', 'https://pubmed.ncbi.nlm.nih.gov/26817740'],
  ['Anderson et al. (2016). Quantification of seasonal-long physical load in soccer players with different starting status from the English Premier League. J Sports Sci', 'https://pubmed.ncbi.nlm.nih.gov/26915393/'],
  ['Kelly et al. (2019). Quantification of training and match-load distribution across a season in elite English Premier League soccer players. Science and Medicine in Football', 'https://unleash.catapult.com/wp-content/uploads/research/Football%20(Soccer)/Kelly%20(2019)%20Quantification%20of%20training%20and%20match-load%20distribution%20across%20a%20season%20in%20elite%20English%20Premier%20Leauge%20soccer%20players.pdf'],
];
const MD_DAYS = ['MD+1', 'MD+2', 'MD-6', 'MD-5', 'MD-4', 'MD-3', 'MD-2', 'MD-1', 'MD'];
interface Suggest { weeks: number; need: number; targets: Record<string, Record<string, number>> }

function ThresholdsCard() {
  const q = useApi<LoadSettings>(clubPath('load-settings/'));
  const [draft, setDraft] = useState<Record<string, string> | null>(null);
  const [mdDraft, setMdDraft] = useState<Record<string, Record<string, string>> | null>(null);
  const [suggestMsg, setSuggestMsg] = useState('');
  const [err, setErr] = useState('');
  const [saved, setSaved] = useState(false);
  const d = q.data;
  const val = (k: string) => draft?.[k] ?? String(d?.values[k] ?? '');
  const save = (values: Record<string, string | number>, md_targets?: Record<string, Record<string, string | number>>) => {
    setErr(''); setSaved(false);
    api<LoadSettings>(clubPath('load-settings/'), { method: 'PUT', body: JSON.stringify({ values, md_targets: md_targets ?? Object.fromEntries(MD_DAYS.map((k) => [k, { ...(d?.md_targets[k] || {}), ...(mdDraft?.[k] || {}) }])) }) })
      .then((r) => { q.setData(r); setDraft(null); setMdDraft(null); setThresholds(r.values); setSaved(true); })
      .catch((e: ApiError) => setErr(e.detail));
  };
  const fmt = (k: string, v: number) => (Number.isInteger(d?.limits[k]?.step) ? String(v) : num(v, 2));
  return (
    <section className="card">
      <h2>{t('th_title')}</h2>
      <span className="small muted">{t('th_sub')}</span>
      <State loading={q.loading} error={q.error}>
        {d && (
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            {TH_GROUPS.map(([group, keys]) => (<div key={group} style={{ display: 'flex', flexDirection: 'column' }}>
            <span className="small muted" style={{ padding: '12px 0 4px', fontWeight: 500 }}>{t(group)}</span>
            {keys.map((k) => {
              const lim = d.limits[k];
              const changed = Number(val(k)) !== d.defaults[k];
              return (
                <div key={k} className="row" style={{ justifyContent: 'space-between', borderTop: '1px solid var(--line-soft)', padding: '8px 0' }}>
                  <label htmlFor={`th-${k}`} style={{ minWidth: 0 }}>{t(`th_${k}` as never)}
                    <span className="small faint" style={{ display: 'block' }}>{t('th_default', { v: fmt(k, d.defaults[k]) })} · {fmt(k, lim.min)}–{fmt(k, lim.max)}</span></label>
                  <span className="row">
                    {changed && <span className="small muted">{t('th_changed')}</span>}
                    <input id={`th-${k}`} className="input num" type="number" style={{ width: 96, textAlign: 'right' }}
                      min={lim.min} max={lim.max} step={lim.step} value={val(k)}
                      onChange={(e) => { setSaved(false); setDraft({ ...(draft || {}), [k]: e.target.value }); }} />
                  </span>
                </div>
              );
            })}
            </div>))}
          </div>
        )}
      </State>
      {d && <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <span className="small muted" style={{ padding: '8px 0 0', fontWeight: 500 }}>{t('th_md_title')}</span>
        <span className="small muted">{t('th_md_hint', { t: d.md_tolerance, n: d.min_history })}</span>
        <details className="small muted" style={{ lineHeight: 1.5 }}>
          <summary style={{ cursor: 'pointer', color: 'var(--text-2)' }}>{t('th_src_title')}</summary>
          <p style={{ margin: '8px 0' }}>{t('th_src_text')}</p>
          <ul style={{ margin: '0 0 8px', paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 4 }}>
            {SOURCES.map(([label, url]) => <li key={url}><a href={url} target="_blank" rel="noreferrer">{label}</a></li>)}
          </ul>
          <p style={{ margin: 0 }}>{t('th_src_md6')}</p>
        </details>
        <div className="row">
          <button type="button" className="pill" onClick={() => {
            setSuggestMsg('');
            api<Suggest>(clubPath('load-settings/suggest/?weeks=8')).then((r) => {
              const days = Object.keys(r.targets);
              if (!days.length) { setSuggestMsg(t('th_suggest_none', { n: r.need, w: r.weeks })); return; }
              const next: Record<string, Record<string, string>> = { ...(mdDraft || {}) };
              days.forEach((k) => { next[k] = { ...(next[k] || {}), ...Object.fromEntries(MD_MEASURES.filter((m) => r.targets[k][m] != null).map((m) => [m, String(r.targets[k][m])])) }; });
              setMdDraft(next); setSaved(false);
              setSuggestMsg(t('th_suggest_done', { days: days.map((k) => `${k} (${r.targets[k].days})`).join(', '), w: r.weeks }));
            }).catch((e: ApiError) => setSuggestMsg(e.detail));
          }}>{t('th_suggest')}</button>
          {suggestMsg && <span className="small muted">{suggestMsg}</span>}
        </div>
        <div className="scroll"><table>
          <thead><tr><th>{t('pl_md')}</th>{MD_MEASURES.map((m) => <th key={m} style={{ textAlign: 'right' }}>{t(`mm_${m}` as never)}, %</th>)}</tr></thead>
          <tbody>{MD_DAYS.map((k) => (
            <tr key={k}><td><b style={{ fontWeight: 500 }}>{k}</b></td>
              {MD_MEASURES.map((m) => {
                const v = mdDraft?.[k]?.[m] ?? String(d.md_targets[k]?.[m] ?? '');
                const changed = Number(v) !== d.md_targets_default[k]?.[m];
                return (
                  <td key={m} style={{ textAlign: 'right' }}>
                    <input className="input num" type="number" min={5} max={150} aria-label={`${k} ${m}`}
                      style={{ width: 72, textAlign: 'right', minHeight: 32, padding: '4px 8px', borderColor: changed ? 'var(--accent)' : undefined }} value={v}
                      onChange={(e) => { setSaved(false); setMdDraft({ ...(mdDraft || {}), [k]: { ...(mdDraft?.[k] || {}), [m]: e.target.value } }); }} />
                  </td>
                );
              })}
            </tr>
          ))}</tbody>
        </table></div>
      </div>}
      <span className="small muted">{t('th_note')}</span>
      {err && <div role="alert" style={{ color: 'var(--red)' }}>{err}</div>}
      <div className="row">
        <button className="btn" disabled={!draft && !mdDraft} onClick={() => save({ ...(d?.values || {}), ...(draft || {}) })}>{t('save')}</button>
        {(draft || mdDraft) && <button className="pill" onClick={() => { setDraft(null); setMdDraft(null); }}>{t('cancel')}</button>}
        {!!d?.changed.length && <button className="pill" onClick={() => save({}, {})}>{t('th_reset')}</button>}
        {saved && <span className="small" style={{ color: 'var(--green)' }}>{t('saved')}</span>}
      </div>
    </section>
  );
}

interface WConn { player_id: number; player: string; provider: string; connected: boolean; last_sync_at: string | null; needs_reconnect: boolean; error: string }

/** Whoop / Oura: who connected, when the last nights came in, and "fetch now". S&C and medical staff only. */
function WearablesCard() {
  const q = useApi<{ configured: Record<string, boolean>; connections: WConn[] }>(clubPath('wearables/'));
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  if (!q.data) return null;                    // 403 for roles that do not see health data
  const sync = async () => {
    setBusy(true); setMsg('');
    try { const r = await api<{ connections: number; rows: number; errors: number }>(clubPath('wearables/sync/'), { method: 'POST', body: '{}' });
      setMsg(t('wb_synced', { n: r.rows, e: r.errors })); q.reload(); }
    finally { setBusy(false); }
  };
  const anyKeys = Object.values(q.data.configured).some(Boolean);
  return (
    <section className="card">
      <div className="head"><h2>{t('wb_title')}</h2>
        {q.data.connections.length > 0 && <button className="pill" disabled={busy} onClick={sync}>{t('wb_sync')}</button>}</div>
      <span className="small muted">{anyKeys ? t('wb_how') : t('wb_no_keys')}</span>
      {msg && <span className="small" role="status">{msg}</span>}
      {q.data.connections.length > 0 && (
        <div className="scroll"><table><thead><tr><th>{t('player')}</th><th>{t('wb_device')}</th><th>{t('wb_last')}</th><th /></tr></thead>
          <tbody>{q.data.connections.map((c) => (
            <tr key={`${c.player_id}${c.provider}`}><td>{c.player}</td><td>{c.provider === 'oura' ? 'Oura' : 'Whoop'}</td>
              <td>{c.last_sync_at ? new Date(c.last_sync_at).toLocaleString() : '—'}</td>
              <td className="small" style={{ color: c.error ? 'var(--amber)' : undefined }}>{c.needs_reconnect ? t('wb_reconnect') : c.error || ''}</td></tr>))}</tbody></table></div>
      )}
    </section>
  );
}
