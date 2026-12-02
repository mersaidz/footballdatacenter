// Team injuries: who is out now, and the season counted the way UEFA's elite club injury study counts it.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, clubPath, SquadStatus, useApi } from '../api';
import { day, num, t } from '../i18n';
import { useCanEditMedical } from '../components/Availability';
import { Injury, InjuryDialog, SEVERITY_COLOR, w, where } from '../components/Injury';
import { InfoTip, State } from '../components/ui';

interface Summary {
  from: string; to: string; exposure: { match_h: number; training_h: number; total_h: number };
  injuries: number; time_loss: number; days_lost: number; incidence: number | null; incidence_match: number | null;
  incidence_training: number | null; burden: number | null; by_region: { region: string; n: number; days: number }[];
  by_severity: Record<string, number>; by_context: Record<string, number>; by_tissue: Record<string, number>;
  by_mechanism?: Record<string, number>; recurrent?: number;
}
const SEV_ORDER = ['ongoing', 'severe', 'moderate', 'minor', 'slight', 'no_time_loss'];

export default function Injuries() {
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [open, setOpen] = useState<Injury | 'new' | null>(null);
  const canEdit = useCanEditMedical();
  const from = `${year}-01-01`, to = year === thisYear ? undefined : `${year}-12-31`;
  const range = `from=${from}${to ? `&to=${to}` : ''}`;
  const sum = useApi<Summary>(clubPath(`injuries/summary/?${range}`), [year]);
  const list = useApi<{ results: Injury[] }>(clubPath(`injuries/?${range}&page_size=500`), [year]);
  const current = useApi<{ results: Injury[] }>(clubPath('injuries/?current=true&page_size=200'));
  const squad = useApi<SquadStatus>(canEdit ? clubPath('squad-status/') : null);
  const reload = () => { sum.reload(); list.reload(); current.reload(); };
  const edit = (i: Injury) => api<Injury>(clubPath(`injuries/${i.id}/`)).then(setOpen);
  const s = sum.data;
  const maxDays = Math.max(1, ...(s?.by_region.map((r) => r.days) || [1]));
  const tile = (label: string, value: React.ReactNode, note?: string, tip?: string) => (
    <div className="card" style={{ padding: 14, gap: 4 }}>
      <span className="small muted">{tip ? <InfoTip label={label} text={tip} /> : label}</span>
      <b style={{ fontSize: 26 }} className="num">{value}</b>{note && <span className="small faint">{note}</span>}
    </div>
  );
  return (
    <>
      <header className="top"><span>{t('nav_injuries')}</span></header>
      <div className="page">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1>{t('inj_title')}</h1>
        <div className="row">
          <select className="input" aria-label={t('pl_year')} value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {Array.from({ length: 4 }, (_, i) => thisYear - i).map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
          {canEdit && <button className="btn" onClick={() => setOpen('new')}>{t('inj_new')}</button>}
        </div>
      </div>

      <section className="card">
        <div className="head"><h2>{t('inj_now')}</h2><span className="small muted">{current.data?.results.length ?? 0}</span></div>
        <State loading={current.loading && !current.data} error={current.error} onRetry={current.reload} empty={!!current.data && !current.data.results.length}>
          <div className="scroll"><table><thead><tr><th>{t('player')}</th><th>{t('inj_where')}</th><th>{t('av_status')}</th><th>{t('inj_since')}</th><th style={{ textAlign: 'right' }}>{t('inj_days_so_far')}</th><th>{t('av_expected')}</th></tr></thead>
            <tbody>{current.data?.results.map((i) => (
              <tr key={i.id} style={canEdit ? { cursor: 'pointer' } : undefined} onClick={canEdit ? () => edit(i) : undefined}>
                <td><Link to={`/players/${i.player}`} onClick={(e) => e.stopPropagation()}>{i.player_name}</Link></td>
                <td>{where(i)}</td>
                <td><span className="row" style={{ gap: 6 }}><span className="dot" style={{ background: i.status === 'modified' ? 'var(--amber)' : 'var(--red)' }} />{t(i.status === 'modified' ? 'st_modified' : 'lvl_out')}</span></td>
                <td>{day(i.date)}</td>
                <td className="num" style={{ textAlign: 'right' }}>{Math.max(0, Math.round((Date.now() - new Date(`${i.date}T12:00:00`).getTime()) / 86400000))}</td>
                <td>{i.expected_return ? day(i.expected_return) : '—'}</td>
              </tr>))}</tbody></table></div>
        </State>
      </section>

      <State loading={sum.loading && !sum.data} error={sum.error} onRetry={sum.reload}>
        {s && <>
          <div className="grid" style={{ '--min': '170px' } as React.CSSProperties}>
            {tile(t('inj_count'), s.injuries, t('inj_time_loss_n', { n: s.time_loss }))}
            {tile(t('inj_days_lost'), s.days_lost)}
            {tile(t('inj_incidence'), s.incidence == null ? '—' : num(s.incidence, 1), t('inj_per_1000'), t('inj_incidence_tip'))}
            {tile(t('inj_incidence_mt'), `${s.incidence_match == null ? '—' : num(s.incidence_match, 1)} / ${s.incidence_training == null ? '—' : num(s.incidence_training, 1)}`, t('inj_per_1000'))}
            {tile(t('inj_burden'), s.burden == null ? '—' : num(s.burden, 0), t('inj_burden_note'), t('inj_burden_tip'))}
          </div>
          <span className="small faint">{t('inj_exposure', { m: num(s.exposure.match_h, 0), tr: num(s.exposure.training_h, 0) })}</span>
          <div className="grid" style={{ '--min': '320px' } as React.CSSProperties}>
            <section className="card"><h2>{t('inj_by_region')}</h2>
              {!s.by_region.length ? <span className="small muted">{t('inj_none')}</span> : s.by_region.map((r) => (
                <div key={r.region} className="row" style={{ flexWrap: 'nowrap' }}>
                  <span className="small" style={{ width: 130, flexShrink: 0 }}>{w('ir_', r.region)}</span>
                  <span style={{ height: 10, borderRadius: 5, background: 'var(--accent)', width: `${(r.days / maxDays) * 55}%`, minWidth: 4 }} />
                  <span className="small num">{r.n} · {r.days} {t('days_short')}</span>
                </div>))}
            </section>
            <section className="card"><h2>{t('inj_severity')}</h2>
              {SEV_ORDER.filter((k) => s.by_severity[k]).map((k) => (
                <div key={k} className="row" style={{ justifyContent: 'space-between' }}>
                  <span className="row small" style={{ gap: 6 }}><span className="dot" style={{ background: SEVERITY_COLOR[k] }} />{w('sv_', k)}</span><b className="num">{s.by_severity[k]}</b>
                </div>))}
              <h2>{t('inj_context')}</h2>
              <div className="row">{Object.entries(s.by_context).map(([k, v]) => <span key={k} className="badge" style={{ background: 'rgba(var(--fg-rgb),0.07)' }}>{w('ic_', k)} · {v}</span>)}</div>
              {s.by_mechanism && <><h2>{t('inj_mechanism')}</h2>
                <div className="row">{Object.entries(s.by_mechanism).map(([k, v]) => <span key={k} className="badge" style={{ background: 'rgba(var(--fg-rgb),0.07)' }}>{k === 'unknown' ? t('unknown') : w('im_', k)} · {v}</span>)}</div>
                <span className="small muted">{t('inj_recurrent_n', { n: s.recurrent ?? 0 })}</span></>}
            </section>
          </div>
        </>}
      </State>

      <section className="card">
        <h2>{t('inj_all', { y: year })}</h2>
        <State loading={list.loading && !list.data} error={list.error} onRetry={list.reload} empty={!!list.data && !list.data.results.length}>
          <div className="scroll"><table><thead><tr><th>{t('inj_date')}</th><th>{t('player')}</th><th>{t('inj_where')}</th><th>{t('inj_context')}</th><th style={{ textAlign: 'right' }}>{t('inj_days')}</th><th>{t('inj_severity')}</th></tr></thead>
            <tbody>{list.data?.results.map((i) => (
              <tr key={i.id} style={canEdit ? { cursor: 'pointer' } : undefined} onClick={canEdit ? () => edit(i) : undefined}>
                <td>{day(i.date)}</td><td>{i.player_name}</td><td>{where(i)}</td><td>{w('ic_', i.context)}</td>
                <td className="num" style={{ textAlign: 'right' }}>{i.days_lost ?? '…'}</td>
                <td><span className="row" style={{ gap: 6 }}><span className="dot" style={{ background: SEVERITY_COLOR[i.severity] }} />{w('sv_', i.severity)}</span></td>
              </tr>))}</tbody></table></div>
        </State>
        <span className="small faint">{t('inj_method')}</span>
      </section>
      {open && <InjuryDialog injury={open === 'new' ? null : open}
        players={(squad.data?.players || []).map((p) => ({ id: p.player_id, name: p.name }))} onClose={(saved) => { setOpen(null); if (saved) reload(); }} />}
      </div>
    </>
  );
}
