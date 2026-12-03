// Injury journal (IOC 2020 classification). Medical staff write; coaches see region, side, tissue, status and return.
import { useEffect, useState } from 'react';
import { api, ApiError, clubPath } from '../api';
import { day, Key, num, t } from '../i18n';
import { useCanEditMedical } from './Availability';

export interface LoadBefore { sessions_7d: number; sessions_28d: number; distance_7d: number; distance_usual_week: number; distance_ratio: number | null;
  hsr_7d: number; hsr_usual_week: number; hsr_ratio: number | null; enough_history: boolean }
export interface Injury {
  id: number; player: number; player_name: string; date: string; context: string; body_region: string; side: string; tissue: string;
  return_date: string | null; days_lost: number | null; severity: string; status: 'unavailable' | 'modified' | 'available' | null; expected_return: string | null;
  pathology?: string; onset?: string; mechanism?: string; recurrence?: string; diagnosis?: string; notes?: string; load_before?: LoadBefore | null;
}

export const REGIONS = ['head', 'neck', 'shoulder', 'upper_arm', 'elbow', 'forearm', 'wrist', 'hand', 'chest', 'thoracic_spine', 'lumbosacral',
  'abdomen', 'hip_groin', 'thigh', 'knee', 'lower_leg', 'ankle', 'foot', 'region_unspecified'];
export const SIDES = ['left', 'right', 'both', 'central'];
export const TISSUES = ['muscle_tendon', 'ligament_joint', 'bone', 'cartilage', 'nervous', 'superficial', 'vessels', 'tissue_unspecified'];
export const PATHOLOGIES: Record<string, string[]> = {
  muscle_tendon: ['muscle_injury', 'muscle_contusion', 'muscle_compartment', 'tendinopathy', 'tendon_rupture'],
  ligament_joint: ['joint_sprain', 'chronic_instability'], bone: ['fracture', 'bone_stress', 'bone_contusion', 'avulsion'],
  cartilage: ['cartilage_injury', 'arthritis', 'synovitis', 'bursitis'], nervous: ['concussion', 'nerve_injury'],
  superficial: ['contusion', 'laceration', 'abrasion'], vessels: ['vascular_trauma'], tissue_unspecified: ['unspecified'],
};
export const SEVERITY_COLOR: Record<string, string> = { ongoing: 'var(--red)', severe: 'var(--red)', moderate: 'var(--amber)', minor: 'var(--accent)', slight: 'var(--green)', no_time_loss: 'var(--faint)' };

export const w = (prefix: string, v: string | null | undefined) => (v ? t(`${prefix}${v}` as Key) : '—');
export const where = (i: Pick<Injury, 'body_region' | 'side' | 'tissue'>) =>
  [w('ir_', i.body_region), i.side ? w('is_', i.side).toLowerCase() : '', w('it_', i.tissue).toLowerCase()].filter(Boolean).join(', ');
const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };

function Pick({ label, value, options, prefix, onChange, required }:
  { label: string; value: string; options: string[]; prefix: string; onChange: (v: string) => void; required?: boolean }) {
  return (
    <label className="q"><span>{label}</span>
      <select className="input" value={value} required={required} onChange={(e) => onChange(e.target.value)}>
        {!required && <option value="">—</option>}
        {required && !value && <option value="" disabled>—</option>}
        {options.map((o) => <option key={o} value={o}>{t(`${prefix}${o}` as Key)}</option>)}
      </select>
    </label>
  );
}

/** New injury or edit one. `players` lets the team page pick the player; the profile passes one. */
export function InjuryDialog({ injury, player, players, onClose }:
  { injury: Injury | null; player?: { id: number; name: string }; players?: { id: number; name: string }[]; onClose: (saved: boolean) => void }) {
  const [f, setF] = useState({
    player: injury?.player ?? player?.id ?? 0, date: injury?.date ?? today(), context: injury?.context ?? 'training',
    body_region: injury?.body_region ?? '', side: injury?.side ?? '', tissue: injury?.tissue ?? '', pathology: injury?.pathology ?? '',
    onset: injury?.onset ?? 'acute', mechanism: injury?.mechanism ?? '', recurrence: injury?.recurrence ?? 'new',
    diagnosis: injury?.diagnosis ?? '', notes: injury?.notes ?? '', return_date: injury?.return_date ?? '',
    new_status: injury ? (injury.status === 'modified' ? 'modified' : 'unavailable') : 'unavailable', new_expected_return: injury?.expected_return ?? '',
  });
  const set = (k: keyof typeof f) => (v: string | number) => setF((x) => ({ ...x, [k]: v, ...(k === 'tissue' ? { pathology: '' } : {}) }));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose(false);
    window.addEventListener('keydown', esc); return () => window.removeEventListener('keydown', esc);
  }, [onClose]);
  // Closing the injury is its own step: while it is open the status and the expected return are what everyone reads.
  const [closing, setClosing] = useState(!!injury?.return_date);
  const back = closing && !!f.return_date;
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('');
    const body: Record<string, unknown> = { ...f, return_date: f.return_date || null, new_expected_return: f.new_expected_return || null };
    if (back) delete body.new_status;
    try {
      await api(clubPath(injury ? `injuries/${injury.id}/` : 'injuries/'), { method: injury ? 'PATCH' : 'POST', body: JSON.stringify(body) });
      onClose(true);
    } catch (x) { setErr((x as ApiError).detail); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!injury || !window.confirm(t('inj_delete_q'))) return;
    await api(clubPath(`injuries/${injury.id}/`), { method: 'DELETE' }); onClose(true);
  };
  const name = player?.name ?? injury?.player_name;
  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-label={injury ? t('inj_edit') : t('inj_new')} onClick={(e) => e.target === e.currentTarget && onClose(false)}>
      <form className="card dialog" onSubmit={save} style={{ maxWidth: 640 }}>
        <div className="head">
          <div><h2>{name || t('inj_new')}</h2><span className="small muted">{injury ? t('inj_edit') : t('inj_new')}</span></div>
          <button type="button" className="pill" onClick={() => onClose(false)}>{t('close')}</button>
        </div>
        {err && <div role="alert" style={{ color: 'var(--red)' }}>{err}</div>}
        {!player && !injury && players && (
          <label className="q"><span>{t('player')}</span>
            <select className="input" required value={f.player || ''} onChange={(e) => set('player')(Number(e.target.value))}>
              <option value="" disabled>—</option>
              {players.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
        )}
        <div className="grid" style={{ '--min': '180px' } as React.CSSProperties}>
          <label className="q"><span>{t('inj_date')}</span><input className="input" type="date" required max={today()} value={f.date} onChange={(e) => set('date')(e.target.value)} /></label>
          <Pick label={t('inj_context')} value={f.context} options={['match', 'training', 'other']} prefix="ic_" onChange={set('context')} required />
          <Pick label={t('inj_region')} value={f.body_region} options={REGIONS} prefix="ir_" onChange={set('body_region')} required />
          <Pick label={t('inj_side')} value={f.side} options={SIDES} prefix="is_" onChange={set('side')} />
          <Pick label={t('inj_tissue')} value={f.tissue} options={TISSUES} prefix="it_" onChange={set('tissue')} required />
          <Pick label={t('inj_pathology')} value={f.pathology} options={PATHOLOGIES[f.tissue] || []} prefix="ip_" onChange={set('pathology')} />
          <Pick label={t('inj_onset')} value={f.onset} options={['acute', 'gradual', 'repetitive_sudden']} prefix="io_" onChange={set('onset')} required />
          <Pick label={t('inj_mechanism')} value={f.mechanism} options={['non_contact', 'indirect_contact', 'direct_contact']} prefix="im_" onChange={set('mechanism')} />
          <Pick label={t('inj_recurrence')} value={f.recurrence} options={['new', 'recurrence', 'exacerbation']} prefix="ie_" onChange={set('recurrence')} required />
        </div>
        <label className="q"><span>{t('av_diagnosis')}</span><input className="input" value={f.diagnosis} maxLength={300} onChange={(e) => set('diagnosis')(e.target.value)} /></label>
        <label className="q"><span>{t('av_notes')}</span><textarea className="input" rows={3} value={f.notes} onChange={(e) => set('notes')(e.target.value)} /></label>
        {!closing && <div className="grid" style={{ '--min': '180px' } as React.CSSProperties}>
          <label className="q"><span>{t('av_status')}</span>
            <select className="input" value={f.new_status} onChange={(e) => set('new_status')(e.target.value)}>
              <option value="unavailable">{t('lvl_out')}</option><option value="modified">{t('st_modified')}</option>
              {!injury && <option value="none">{t('inj_no_time_loss')}</option>}
            </select></label>
          {f.new_status !== 'none' && <label className="q"><span>{t('av_expected')}</span><input className="input" type="date" min={f.date} value={f.new_expected_return} onChange={(e) => set('new_expected_return')(e.target.value)} /></label>}
        </div>}
        <label className="row small" style={{ gap: 8 }}>
          <input type="checkbox" checked={closing} onChange={(e) => { setClosing(e.target.checked); if (!e.target.checked) set('return_date')(''); }} />
          {t('inj_closed_q')}
        </label>
        {closing && <div className="grid" style={{ '--min': '180px', alignItems: 'end' } as React.CSSProperties}>
          <label className="q"><span>{t('inj_return')}</span><input className="input" type="date" required min={f.date} max={today()} value={f.return_date} onChange={(e) => set('return_date')(e.target.value)} /></label>
          <span className="small muted">{t('inj_closed_hint')}</span>
        </div>}
        {injury?.load_before && <LoadBeforeLine lb={injury.load_before} />}
        <p className="small muted" style={{ margin: 0 }}>{t('inj_visibility')}</p>
        <div className="row" style={{ justifyContent: 'space-between' }}>
          {injury ? <button type="button" className="linkbtn" style={{ color: 'var(--red)' }} onClick={remove}>{t('inj_delete')}</button> : <span />}
          <button className="btn" disabled={busy}>{t('save')}</button>
        </div>
      </form>
    </div>
  );
}

export function LoadBeforeLine({ lb }: { lb: LoadBefore }) {
  if (!lb.enough_history) return <span className="small faint">{t('inj_lb_short')}</span>;
  const r = (v: number | null) => (v == null ? '—' : `×${num(v, 2)}`);
  const color = (v: number | null) => (v == null ? undefined : v >= 1.5 ? 'var(--red)' : v <= 0.6 ? 'var(--amber)' : undefined);
  return (
    <span className="small">
      {t('inj_lb')}: {t('dist_short')} <b style={{ color: color(lb.distance_ratio) }}>{r(lb.distance_ratio)}</b> · HSR <b style={{ color: color(lb.hsr_ratio) }}>{r(lb.hsr_ratio)}</b>
      <span className="faint"> ({lb.sessions_7d} {t('inj_lb_sessions')})</span>
    </span>
  );
}

/** Player profile: injury history and, for medical staff, "new injury". */
export function InjuryHistory({ player, injuries, onChanged }: { player: { id: number; name: string }; injuries: Injury[]; onChanged: () => void }) {
  const canEdit = useCanEditMedical();
  const [open, setOpen] = useState<Injury | 'new' | null>(null);
  const full = (i: Injury) => api<Injury>(clubPath(`injuries/${i.id}/`)).then((x) => setOpen(x));
  return (
    <section className="card">
      <div className="head"><h2>{t('inj_history')}</h2>
        {canEdit && <button type="button" className="pill" onClick={() => setOpen('new')}>{t('inj_new')}</button>}</div>
      {!injuries.length ? <span className="small muted">{t('inj_none')}</span> : (
        <div className="scroll"><table><thead><tr><th>{t('inj_date')}</th><th>{t('inj_where')}</th><th>{t('inj_context')}</th><th style={{ textAlign: 'right' }}>{t('inj_days')}</th><th>{t('inj_severity')}</th></tr></thead>
          <tbody>{injuries.map((i) => (
            <tr key={i.id} style={canEdit ? { cursor: 'pointer' } : undefined} onClick={canEdit ? () => full(i) : undefined}>
              <td>{day(i.date)}</td><td>{where(i)}{i.diagnosis ? <span className="small muted"> · {i.diagnosis}</span> : null}</td><td>{w('ic_', i.context)}</td>
              <td className="num" style={{ textAlign: 'right' }}>{i.days_lost ?? '…'}</td>
              <td><span className="row" style={{ gap: 6 }}><span className="dot" style={{ background: SEVERITY_COLOR[i.severity] }} />{w('sv_', i.severity)}</span></td>
            </tr>))}</tbody></table></div>
      )}
      {open && <InjuryDialog injury={open === 'new' ? null : open} player={player} onClose={(saved) => { setOpen(null); if (saved) onChanged(); }} />}
    </section>
  );
}
