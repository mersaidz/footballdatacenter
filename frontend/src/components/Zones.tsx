// Pitch zones from OpenField's 10 Hz positions: distance, HSR and sprint by third and channel (the template's 3×3),
// always seen attacking left → right, the 2nd half turned round.
import { useEffect, useState } from 'react';
import { api, ApiError, clubPath, download, useApi } from '../api';
import { getLang, Key, num, t } from '../i18n';
import { Seg } from './ui';

type Kind = 'dist' | 'hsr' | 'spr';
type Vals = Record<Kind, Record<string, number>>;
interface ZPlayer { player_id: number; name: string; n: number | null; values: Vals; no_gps_s: number; off_pitch_m: number }
interface ZResult { venue: { id: number; name: string; length: number; width: number; issues: string[] }; attack_first: 'br' | 'bl';
  direction_source: 'kickoff' | 'goalkeeper' | 'manual'; direction_checked: boolean; hsr_kmh: number; sprint_kmh: number;
  computed_at: string; team: Vals; players: ZPlayer[] }
export interface Venue { id: number; name: string; is_home: boolean; bl_lat: number; bl_lon: number; br_lat: number; br_lon: number;
  tl_lat: number; tl_lon: number; geometry: { length: number; width: number; angle: number; issues: string[] } }

const THIRDS = ['def', 'mid', 'att'] as const;
const CHANNELS = ['left', 'central', 'right'] as const;

/** A pitch seen from above, attacking left → right, 3 thirds × 3 channels shaded by their share.
 *  The thirds are named under it, the channels beside it and the attack arrow below, so it reads without the note. */
export function PitchGrid({ v, kind }: { v: Vals; kind: Kind }) {
  const vals = v[kind] || {};
  const cells = CHANNELS.flatMap((c) => THIRDS.map((th) => vals[`${c}_${th}`] || 0));
  const total = cells.reduce((a, b) => a + b, 0);
  const max = Math.max(1, ...cells);
  const W = 360, H = 240, L = 18;
  const halo = { stroke: 'var(--card)', strokeWidth: 3, strokeOpacity: 0.7, paintOrder: 'stroke' } as const;
  return (
    <svg viewBox={`0 0 ${W + L + 4} ${H + 52}`} style={{ width: '100%', maxWidth: 520 }} role="img" aria-label={t('zn_pitch')}>
      <g transform={`translate(${L},4)`}>
        {CHANNELS.map((c, ri) => THIRDS.map((th, ci) => {
          const m = vals[`${c}_${th}`] || 0;
          const x = (ci * W) / 3, y = (ri * H) / 3;
          return (
            <g key={`${c}${th}`}>
              <rect x={x} y={y} width={W / 3} height={H / 3} fill="var(--accent)" fillOpacity={0.06 + 0.6 * (m / max)} />
              <text x={x + W / 6} y={y + H / 6 - 2} textAnchor="middle" fontSize="15" fontWeight="600" fill="var(--text)" className="num" {...halo}>{num(m)}</text>
              <text x={x + W / 6} y={y + H / 6 + 15} textAnchor="middle" fontSize="11" fill="var(--text-2)" {...halo}>{total ? `${Math.round((m / total) * 100)}%` : ''}</text>
            </g>
          );
        }))}
        <g fill="none" stroke="rgba(var(--fg-rgb),0.35)" strokeWidth="1.2">
          <rect x="0" y="0" width={W} height={H} />
          <line x1={W / 2} y1="0" x2={W / 2} y2={H} /><circle cx={W / 2} cy={H / 2} r="26" />
          <rect x="0" y={H * 0.21} width={W * 0.157} height={H * 0.58} /><rect x={W * 0.843} y={H * 0.21} width={W * 0.157} height={H * 0.58} />
          <rect x="0" y={H * 0.37} width={W * 0.052} height={H * 0.26} /><rect x={W * 0.948} y={H * 0.37} width={W * 0.052} height={H * 0.26} />
        </g>
        <g stroke="rgba(var(--fg-rgb),0.18)" strokeDasharray="3 4">
          <line x1={W / 3} y1="0" x2={W / 3} y2={H} /><line x1={(2 * W) / 3} y1="0" x2={(2 * W) / 3} y2={H} />
          <line x1="0" y1={H / 3} x2={W} y2={H / 3} /><line x1="0" y1={(2 * H) / 3} x2={W} y2={(2 * H) / 3} />
        </g>
        {total > 0 && CHANNELS.flatMap((c, ri) => THIRDS.map((th, ci) => (vals[`${c}_${th}`] || 0) === Math.max(...cells) && (
          <rect key={`top${c}${th}`} x={(ci * W) / 3 + 1.5} y={(ri * H) / 3 + 1.5} width={W / 3 - 3} height={H / 3 - 3} fill="none" stroke="var(--accent)" strokeWidth="2" rx="3" />
        )))}
        <g fontSize="10" fill="var(--muted)" textAnchor="middle">
          {CHANNELS.map((c, ri) => <text key={c} transform={`translate(-7,${(ri + 0.5) * (H / 3)}) rotate(-90)`}>{t(`zn_ch_${c}` as Key)}</text>)}
          {THIRDS.map((th, ci) => <text key={th} x={(ci + 0.5) * (W / 3)} y={H + 16}>{t(`zn_${th}` as Key)}</text>)}
        </g>
        <g stroke="var(--text-2)" strokeWidth="1.5" fill="none">
          <line x1={W / 2 - 70} y1={H + 36} x2={W / 2 + 70} y2={H + 36} /><path d={`M${W / 2 + 62} ${H + 31} l8 5 l-8 5`} />
        </g>
        <text x={W / 2} y={H + 32} textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--text-2)" {...halo}>{t('zn_attack_arrow')}</text>
      </g>
    </svg>
  );
}

/** Where most of it was, in words, for the side panel. */
function topZone(v: Vals, kind: Kind) {
  const vals = v[kind] || {};
  let best = '', m = 0;
  for (const c of CHANNELS) for (const th of THIRDS) if ((vals[`${c}_${th}`] || 0) > m) { m = vals[`${c}_${th}`]; best = `${t(`zn_${th}` as Key)} · ${t(`zn_ch_${c}` as Key)}`; }
  return m ? t('zn_top', { zone: best.toLowerCase() }) : '';
}

/** Whether the attacking direction can be trusted: a quiet line when it can, an amber one when it can't. */
function Direction({ r }: { r: ZResult }) {
  const ok = r.direction_checked || r.direction_source === 'manual';
  const text = r.direction_source === 'manual' ? t('zn_dir_manual') : r.direction_checked
    ? t('zn_dir_ok', { src: t(`zn_src_short_${r.direction_source}` as Key) }) : t('zn_dir_check');
  return (
    <div role={ok ? undefined : 'alert'} className="row small" style={{ gap: 8, alignItems: 'flex-start', padding: ok ? 0 : '8px 12px', borderRadius: 8,
      background: ok ? 'transparent' : 'rgba(245,196,81,0.10)', color: ok ? 'var(--muted)' : 'var(--amber)' }}>
      <span style={{ width: 8, height: 8, borderRadius: 4, marginTop: 5, flex: 'none', background: ok ? 'var(--green)' : 'var(--amber)' }} />
      <span style={{ flex: 1, minWidth: 0 }}>{text}</span>
    </div>
  );
}

/** A pitch whose size is not a football pitch means the corners (or the detection) went wrong: say so before anyone reads the grid. */
function PitchWarning({ r }: { r: ZResult }) {
  if (!r.venue.issues?.length) return null;
  return (
    <div role="alert" className="row small" style={{ gap: 8, alignItems: 'flex-start', padding: '8px 12px', borderRadius: 8, background: 'rgba(245,196,81,0.10)', color: 'var(--amber)' }}>
      <span style={{ width: 8, height: 8, borderRadius: 4, marginTop: 5, flex: 'none', background: 'var(--amber)' }} />
      <span style={{ flex: 1, minWidth: 0 }}>{t('zn_pitch_odd', { l: num(r.venue.length, 0), w: num(r.venue.width, 0) })}</span>
    </div>
  );
}

function Splits({ v, kind }: { v: Vals; kind: Kind }) {
  const s = v[kind] || {};
  const row = (keys: string[]) => (
    <div className="row" style={{ gap: 16 }}>{keys.map((k) => <span key={k} className="small"><span className="muted">{t(`zn_${k}` as Key)} </span><b className="num" style={{ fontWeight: 500 }}>{num(s[k] || 0)}</b></span>)}</div>
  );
  return <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>{row(['half1', 'half2'])}{row(['own', 'opp'])}{row(['def', 'mid', 'att'])}{row(['left', 'central', 'right'])}</div>;
}

/** Match page: count the zones (venue, direction) and read them for the team and each player. */
export function MatchZones({ sessionId }: { sessionId: number }) {
  const [res, setRes] = useState<ZResult | null | 'none'>(null);
  const venues = useApi<Venue[]>(clubPath('venues/'));
  const [kind, setKind] = useState<Kind>('hsr');
  const [who, setWho] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [venue, setVenue] = useState<number | '' | 'detect'>('');
  const [attack, setAttack] = useState<'auto' | 'br' | 'bl'>('auto');
  useEffect(() => {
    api<ZResult>(clubPath(`sessions/${sessionId}/zones/`)).then((r) => { setRes(r); setVenue(r.venue.id); setAttack(r.direction_source === 'manual' ? r.attack_first : 'auto'); })
      .catch((e: ApiError) => setRes(e.status === 404 ? 'none' : null));
  }, [sessionId]);
  const run = async () => {
    setBusy(true); setErr('');
    try {
      const r = await api<ZResult>(clubPath(`sessions/${sessionId}/zones/`), { method: 'POST', body: JSON.stringify({ venue: venue || null, attack }) });
      setRes(r); setVenue(r.venue.id); venues.reload();
    } catch (e) { setErr((e as ApiError).detail); } finally { setBusy(false); }
  };
  const r = res && res !== 'none' ? res : null;
  const p = r && who ? r.players.find((x) => x.player_id === who) : null;
  const v = p ? p.values : r?.team;
  return (
    <section className="card">
      <div className="head"><h2>{t('zn_title')}</h2>
        <div className="row">
          <select className="input" style={{ maxWidth: '100%', minWidth: 0 }} aria-label={t('zn_venue')} value={venue} onChange={(e) => setVenue(e.target.value === 'detect' ? 'detect' : e.target.value ? Number(e.target.value) : '')}>
            <option value="">{t('zn_home_venue')}</option>
            {(venues.data || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            <option value="detect">{t('zn_detect')}</option>
          </select>
          <select className="input" aria-label={t('zn_attack')} value={attack} onChange={(e) => setAttack(e.target.value as 'auto')}>
            <option value="auto">{t('zn_attack_auto')}</option><option value="br">{t('zn_attack_br')}</option><option value="bl">{t('zn_attack_bl')}</option>
          </select>
          <button className="btn" disabled={busy} onClick={run}>{busy ? t('zn_counting') : r ? t('zn_recount') : t('zn_count')}</button>
        </div>
      </div>
      {err && <span role="alert" className="small" style={{ color: 'var(--red)' }}>{err}</span>}
      {res === 'none' && !err && <span className="small muted">{venues.data && !venues.data.length ? t('zn_no_venue') : t('zn_not_yet')}</span>}
      {r && v && <>
        <PitchWarning r={r} />
        <Direction r={r} />
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <Seg value={kind} options={[{ value: 'dist', label: t('zn_dist') }, { value: 'hsr', label: `HSR ≥ ${num(r.hsr_kmh, 1)}` }, { value: 'spr', label: `${t('zn_spr')} ≥ ${num(r.sprint_kmh, 1)}` }]} onChange={setKind} label={t('zn_kind')} />
          <select className="input" style={{ maxWidth: '100%' }} aria-label={t('player')} value={who ?? ''} onChange={(e) => setWho(e.target.value ? Number(e.target.value) : null)}>
            <option value="">{t('zn_team')}</option>
            {r.players.map((x) => <option key={x.player_id} value={x.player_id}>{x.n ? `${x.n} ` : ''}{x.name}</option>)}
          </select>
        </div>
        <div className="grid" style={{ '--min': '320px', alignItems: 'center' } as React.CSSProperties}>
          <PitchGrid v={v} kind={kind} />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <span><span className="muted small">{t('zn_total')} </span><b className="num" style={{ fontSize: 24, fontWeight: 600 }}>{num(v[kind]?.total || 0)} {t('zn_m')}</b></span>
            {topZone(v, kind) && <span className="small" style={{ color: 'var(--accent-text)' }}>{topZone(v, kind)}</span>}
            <Splits v={v} kind={kind} />
            {p && p.no_gps_s > 0 && <span className="small muted">{t('zn_no_gps', { s: p.no_gps_s })}</span>}
            {p && p.off_pitch_m > 0 && <span className="small muted">{t('zn_off_pitch', { m: num(p.off_pitch_m) })}</span>}
          </div>
        </div>
        <span className="small muted">
          {t('zn_how', { v: r.venue.name, l: num(r.venue.length, 0), w: num(r.venue.width, 0) })}
        </span>
      </>}
    </section>
  );
}

/** Player profile: his zones over the season, against nothing but himself. */
export function PlayerZonesCard({ playerId }: { playerId: number }) {
  const y = new Date().getFullYear();
  const q = useApi<{ matches: number; values: Vals }>(clubPath(`players/${playerId}/zones/?from=${y}-01-01`), [playerId]);
  const [kind, setKind] = useState<Kind>('hsr');
  if (!q.data || !q.data.matches) return null;
  return (
    <section className="card">
      <div className="head"><h2>{t('zn_season')}</h2><span className="small muted">{t('zn_matches', { n: q.data.matches })}</span></div>
      <Seg value={kind} options={[{ value: 'dist', label: t('zn_dist') }, { value: 'hsr', label: 'HSR' }, { value: 'spr', label: t('zn_spr') }]} onChange={setKind} label={t('zn_kind')} />
      <div className="grid" style={{ '--min': '320px', alignItems: 'center' } as React.CSSProperties}>
        <PitchGrid v={q.data.values} kind={kind} />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <span><span className="muted small">{t('zn_total')} </span><b className="num" style={{ fontSize: 24, fontWeight: 600 }}>{num(q.data.values[kind]?.total || 0)} {t('zn_m')}</b></span>
          {topZone(q.data.values, kind) && <span className="small" style={{ color: 'var(--accent-text)' }}>{topZone(q.data.values, kind)}</span>}
          <Splits v={q.data.values} kind={kind} />
        </div>
      </div>
    </section>
  );
}

/** Settings: venues (three pitch corners), with the length, width and corner angle to check them. */
export function VenuesCard({ canEdit }: { canEdit: boolean }) {
  const q = useApi<Venue[]>(clubPath('venues/'));
  const empty = { name: '', is_home: true, bl_lat: '', bl_lon: '', br_lat: '', br_lon: '', tl_lat: '', tl_lon: '' };
  const [f, setF] = useState<Record<string, string | boolean> | null>(null);
  const [edit, setEdit] = useState<number | null>(null);
  const [err, setErr] = useState('');
  const y = new Date().getFullYear();
  const save = async () => {
    setErr('');
    const body = Object.fromEntries(Object.entries(f!).map(([k, v]) => [k, typeof v === 'string' && k !== 'name' ? Number(v.replace(',', '.')) : v]));
    try { await api(clubPath(edit ? `venues/${edit}/` : 'venues/'), { method: edit ? 'PUT' : 'POST', body: JSON.stringify(body) }); setF(null); setEdit(null); q.reload(); }
    catch (e) { setErr((e as ApiError).detail); }
  };
  const field = (k: string, label: string) => (
    <label className="q"><span>{label}</span><input className="input" inputMode="decimal" value={String(f![k])} onChange={(e) => setF({ ...f!, [k]: e.target.value })} /></label>
  );
  return (
    <section className="card">
      <div className="head"><h2>{t('zn_venues')}</h2>
        <div className="row">
          <button className="pill" onClick={() => download(clubPath(`zones/export.xlsx?from=${y}-01-01&lang=${getLang()}`), `pitch-zones-${y}.xlsx`).catch(() => alert(t('download_failed')))}>{t('zn_export')}</button>
          {canEdit && !f && <button className="pill" onClick={() => { setF({ ...empty, is_home: !(q.data || []).length }); setEdit(null); }}>{t('zn_add_venue')}</button>}
        </div></div>
      <span className="small muted">{t('zn_venues_hint')}</span>
      {(q.data || []).map((v) => (
        <div key={v.id} className="row" style={{ justifyContent: 'space-between', borderTop: '1px solid var(--line-soft)', paddingTop: 8 }}>
          <span><b style={{ fontWeight: 500 }}>{v.name}</b>{v.is_home && <span className="small muted"> · {t('zn_home')}</span>}</span>
          <span className="row small">
            <span className="num">{num(v.geometry.length, 1)} × {num(v.geometry.width, 1)} {t('zn_m')}, {num(v.geometry.angle, 1)}°</span>
            {v.geometry.issues.length > 0 && <span style={{ color: 'var(--amber)' }}>{t('zn_check_corners')}</span>}
            {canEdit && <button className="linkbtn" onClick={() => { setEdit(v.id); setF(Object.fromEntries(Object.entries(v).filter(([k]) => k !== 'id' && k !== 'geometry').map(([k, x]) => [k, typeof x === 'number' ? String(x) : x])) as Record<string, string | boolean>); }}>{t('zn_edit')}</button>}
          </span>
        </div>
      ))}
      {f && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, borderTop: '1px solid var(--line-soft)', paddingTop: 12 }}>
          {err && <span role="alert" className="small" style={{ color: 'var(--red)' }}>{err}</span>}
          <label className="q"><span>{t('zn_venue_name')}</span><input className="input" value={String(f.name)} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <div className="grid" style={{ '--min': '160px' } as React.CSSProperties}>
            {field('bl_lat', t('zn_bl') + ' · lat')}{field('bl_lon', t('zn_bl') + ' · lon')}
            {field('br_lat', t('zn_br') + ' · lat')}{field('br_lon', t('zn_br') + ' · lon')}
            {field('tl_lat', t('zn_tl') + ' · lat')}{field('tl_lon', t('zn_tl') + ' · lon')}
          </div>
          <label className="row small"><input type="checkbox" checked={!!f.is_home} onChange={(e) => setF({ ...f, is_home: e.target.checked })} />{t('zn_is_home')}</label>
          <div className="row"><button className="btn" onClick={save}>{t('save')}</button><button className="pill" onClick={() => { setF(null); setEdit(null); }}>{t('close')}</button></div>
        </div>
      )}
    </section>
  );
}
