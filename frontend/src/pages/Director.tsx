// Season overview for the sporting director: squad today, minutes, injuries, staff work. No diagnoses, no questionnaire answers.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { clubPath, download, useApi } from '../api';
import { day, getLang, num, t } from '../i18n';
import { w } from '../components/Injury';
import { Bars, State } from '../components/ui';

interface Out { player_id: number; name: string; status: 'unavailable' | 'modified'; reason: string; since: string; expected_return: string | null; region: string | null }
interface MinRow { player_id: number; name: string; n: number | null; gk: boolean; age: number | null; u21: boolean; apps: number; minutes: number; share: number | null; hsr_week: number | null; hsr_vs_starters: number | null }
interface Overview {
  from: string; to: string; team: string; recent_to: string;
  squad: { squad: number; out: Out[]; next_match: { date: string; ready: number; doubtful: number; out: number } | null };
  minutes: { games: number; possible: number; players: MinRow[]; u21_share: number | null; starters_hsr_week: number | null; low_share: number; key_share: number };
  injuries: { now: { time_loss: number; days_lost: number; burden: number | null }; last_year: { time_loss: number; days_lost: number; burden: number | null };
    days_by_month: Record<string, number>; games_missed: { player_id: number; name: string; region: string; games: number; share: number | null; key: boolean; back: boolean }[]; key_games_missed: number };
  staff: { plan_from: string; plan_verdicts: Record<string, number>; corridor: Record<string, number>; checkin_rate_4w: number | null;
    weekly: { week: string; sessions: number; players: number; dist_km: number; hsr_m: number; checkin_rate: number | null }[] };
}

const iso = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);

export default function Director() {
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const range = `from=${year}-01-01${year === thisYear ? '' : `&to=${year}-12-31`}`;
  const q = useApi<Overview>(clubPath(`director/?${range}`), [year]);
  const [busy, setBusy] = useState(false);
  const pdf = (from: string, to: string) => {
    setBusy(true);
    download(clubPath(`reports/director.pdf?from=${from}&to=${to}&lang=${getLang()}`), `director-${from}-${to}.pdf`)
      .catch(() => alert(t('download_failed'))).finally(() => setBusy(false));
  };
  const now = new Date();
  const monthStart = iso(new Date(now.getFullYear(), now.getMonth(), 1));
  const d = q.data;
  const tile = (label: string, value: React.ReactNode, sub: string, color?: string) => (
    <div className="card" style={{ padding: 14, gap: 4 }}><span className="small muted">{label}</span>
      <b style={{ fontSize: 26, color }} className="num">{value}</b><span className="small faint">{sub}</span></div>
  );
  return (
    <>
      <header className="top"><span>{t('nav_director')}</span></header>
      <div className="page">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h1>{t('dr_title')}</h1>
          <div className="row">
            <select className="input" aria-label={t('pl_year')} value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {Array.from({ length: 4 }, (_, i) => thisYear - i).map((y) => <option key={y} value={y}>{y}</option>)}</select>
            <button className="pill" disabled={busy} onClick={() => pdf(monthStart, iso(now))}>{t('dr_pdf_month')}</button>
            <button className="pill" disabled={busy} onClick={() => pdf(`${year}-01-01`, year === thisYear ? iso(now) : `${year}-12-31`)}>{t('dr_pdf_season')}</button>
          </div>
        </div>
        <State loading={q.loading && !d} error={q.error} onRetry={q.reload}>
          {d && <>
            {(() => {
              const out = d.squad.out.filter((o) => o.status === 'unavailable').length, mod = d.squad.out.length - out;
              const nm = d.squad.next_match, b = d.injuries.now.burden, pb = d.injuries.last_year.burden;
              return (
                <div className="grid" style={{ '--min': '160px' } as React.CSSProperties}>
                  {tile(t('dr_avail'), Math.max(0, d.squad.squad - out - mod), t('dr_of_squad', { n: d.squad.squad }))}
                  {tile(t('dr_out'), out, t('dr_modified', { n: mod }), out ? 'var(--red)' : undefined)}
                  {tile(t('dr_next'), nm ? day(nm.date) : '—', nm ? t('dr_next_sub', { r: nm.ready, d: nm.doubtful }) : t('dr_no_next'))}
                  {tile(t('dr_u21'), d.minutes.u21_share != null ? `${d.minutes.u21_share}%` : '—', t('dr_u21_sub'))}
                  {tile(t('inj_burden'), b != null ? num(b, 0) : '—', t('dr_last_year', { v: pb != null ? num(pb, 0) : '—' }))}
                  {tile(t('dr_checkin'), d.staff.checkin_rate_4w != null ? `${d.staff.checkin_rate_4w}%` : '—', t('dr_4w'))}
                </div>
              );
            })()}

            <section className="card">
              <div className="head"><h2>{t('dr_out_now')}</h2><Link className="small" to="/injuries">{t('nav_injuries')} →</Link></div>
              {!d.squad.out.length ? <span className="small muted">{t('dr_all_fit')}</span> : (
                <div className="scroll"><table><thead><tr><th>{t('player')}</th><th>{t('av_reason')}</th><th>{t('av_status')}</th><th>{t('inj_since')}</th><th>{t('av_expected')}</th></tr></thead>
                  <tbody>{d.squad.out.map((o) => (
                    <tr key={o.player_id}><td><Link to={`/players/${o.player_id}`}>{o.name}</Link></td>
                      <td>{t(`av_${o.reason || 'other'}` as never)}{o.region ? ` · ${w('ir_', o.region).toLowerCase()}` : ''}</td>
                      <td><span className="row" style={{ gap: 6 }}><span className="dot" style={{ background: o.status === 'modified' ? 'var(--amber)' : 'var(--red)' }} />{t(o.status === 'modified' ? 'st_modified' : 'lvl_out')}</span></td>
                      <td>{day(o.since)}</td><td>{o.expected_return ? day(o.expected_return) : '—'}</td></tr>))}</tbody></table></div>)}
            </section>

            <section className="card">
              <div className="head"><h2>{t('dr_minutes')}</h2><span className="small muted">{t('dr_games', { n: d.minutes.games })}</span></div>
              <span className="small muted">{t('dr_minutes_hint', { low: d.minutes.low_share, ref: d.minutes.starters_hsr_week ?? '—', d: day(d.recent_to) })}</span>
              <div className="scroll"><table><thead><tr><th>{t('player')}</th><th style={{ textAlign: 'right' }}>{t('dr_age')}</th><th style={{ textAlign: 'right' }}>{t('dr_apps')}</th>
                <th style={{ textAlign: 'right' }}>{t('minutes_short')}</th><th>{t('dr_share')}</th><th style={{ textAlign: 'right' }}>{t('dr_hsr_week')}</th></tr></thead>
                <tbody>{d.minutes.players.map((r) => {
                  const low = (r.share ?? 0) < d.minutes.low_share && !r.gk && r.hsr_vs_starters != null;
                  return (
                    <tr key={r.player_id}>
                      <td><Link to={`/players/${r.player_id}`}>{r.name}</Link>{r.gk && <span className="small faint"> GK</span>}{r.u21 && <span className="badge" style={{ marginLeft: 6, background: 'rgba(var(--fg-rgb),0.07)' }}>U21</span>}</td>
                      <td className="num" style={{ textAlign: 'right' }}>{r.age ?? '—'}</td><td className="num" style={{ textAlign: 'right' }}>{r.apps}</td>
                      <td className="num" style={{ textAlign: 'right' }}>{num(r.minutes)}</td>
                      <td><span className="row" style={{ gap: 8, flexWrap: 'nowrap' }}><span style={{ width: 90, height: 6, borderRadius: 3, background: 'rgba(var(--fg-rgb),0.08)', position: 'relative' }}>
                        <span style={{ position: 'absolute', left: 0, top: 0, bottom: 0, borderRadius: 3, width: `${r.share ?? 0}%`, background: (r.share ?? 0) >= d.minutes.key_share ? 'var(--accent)' : 'var(--faint)' }} /></span>
                        <span className="small num">{r.share != null ? `${r.share}%` : '—'}</span></span></td>
                      <td className="num" style={{ textAlign: 'right' }}>{r.hsr_week != null ? num(r.hsr_week) : '—'}
                        {low && <span className="small" style={{ color: r.hsr_vs_starters! < 70 ? 'var(--amber)' : 'var(--green)' }}> ({r.hsr_vs_starters}%)</span>}</td>
                    </tr>);
                })}</tbody></table></div>
            </section>

            <div className="grid" style={{ '--min': '340px' } as React.CSSProperties}>
              <section className="card">
                <h2>{t('nav_injuries')}</h2>
                <div className="row" style={{ gap: 24 }}>
                  <span><span className="small muted">{t('inj_count')} </span><b className="num">{d.injuries.now.time_loss}</b> <span className="small faint">{t('dr_last_year', { v: d.injuries.last_year.time_loss })}</span></span>
                  <span><span className="small muted">{t('inj_days_lost')} </span><b className="num">{d.injuries.now.days_lost}</b> <span className="small faint">{t('dr_last_year', { v: d.injuries.last_year.days_lost })}</span></span>
                </div>
                {Object.keys(d.injuries.days_by_month).length > 0 && <>
                  <span className="small muted">{t('dr_days_by_month')}</span>
                  <Bars height={110} items={Object.entries(d.injuries.days_by_month).map(([m, v]) => ({ value: v, color: 'var(--accent)', title: `${m}: ${v}`, label: day(`${m}-01`, { month: 'short' }) }))} />
                </>}
                <h2>{t('dr_games_missed')}</h2>
                {!d.injuries.games_missed.length ? <span className="small muted">{t('dr_no_missed')}</span> : d.injuries.games_missed.map((r) => (
                  <div key={r.player_id + r.region} className="row" style={{ justifyContent: 'space-between' }}>
                    <span>{r.name} <span className="small muted">· {w('ir_', r.region).toLowerCase()}{r.key ? ` · ${t('dr_key')}` : ''}{r.back ? '' : ` · ${t('sv_ongoing').toLowerCase()}`}</span></span>
                    <b className="num">{r.games}</b></div>))}
              </section>
              <section className="card">
                <h2>{t('dr_staff')}</h2>
                <span className="small muted">{t('dr_plan_since', { d: day(d.staff.plan_from) })}</span>
                <div className="row">{(['as_planned', 'higher', 'lower'] as const).map((k) => <span key={k} className="badge" style={{ background: 'rgba(var(--fg-rgb),0.07)' }}>{t(`dr_v_${k}` as never)} · {d.staff.plan_verdicts[k] ?? 0}</span>)}</div>
                <div className="row">{(['in', 'mostly_in', 'off'] as const).map((k) => <span key={k} className="badge" style={{ background: 'rgba(var(--fg-rgb),0.07)' }}>{t(`dr_c_${k}` as never)} · {d.staff.corridor[k] ?? 0}</span>)}</div>
                {d.staff.weekly.length > 0 && <>
                  <span className="small muted">{t('dr_weekly')}</span>
                  <Bars height={110} items={d.staff.weekly.map((x) => ({ value: x.dist_km, color: 'var(--accent)', title: `${day(x.week)}: ${num(x.dist_km, 1)} km · HSR ${num(x.hsr_m)} m · ${x.sessions}`, label: day(x.week) }))} />
                </>}
              </section>
            </div>
            <span className="small faint">{t('dr_privacy')}</span>
          </>}
        </State>
      </div>
    </>
  );
}
