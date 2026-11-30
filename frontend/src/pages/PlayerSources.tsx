// "Players across systems": one row per player, one column per data provider, and a review
// queue for links the import was not sure about (fuzzy names, several look-alikes).
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError, clubPath, useApi } from '../api';
import { day, t } from '../i18n';
import { State } from '../components/ui';

interface SrcLink {
  id: number; provider: string; external_id: string; external_name: string; status: 'confirmed' | 'suggested';
  method: string; confidence: number; date_of_birth: string | null; possible_duplicates: number[];
}
interface SrcPlayer { player_id: number; name: string; full_name: string; shirt_number: number | null; date_of_birth: string | null; links: SrcLink[] }
interface Overview { providers: string[]; players: SrcPlayer[]; to_review: number }

export const PROVIDER_LABEL: Record<string, string> = {
  catapult_openfield: 'OpenField', impect: 'IMPECT', wyscout: 'Wyscout', statsbomb: 'StatsBomb',
  statsbomb_open: 'StatsBomb', skillcorner: 'SkillCorner', manual: 'Manual',
};
// OpenField IDs are UUIDs: the first block is enough to tell rows apart.
const shortId = (id: string) => (id.length > 12 ? `${id.slice(0, 8)}…` : id);
const label = (p: string) => PROVIDER_LABEL[p] || p;
const who = (p: SrcPlayer | undefined) => (p ? `${p.shirt_number != null ? `#${p.shirt_number} ` : ''}${p.name}` : '—');

export default function PlayerSources() {
  const q = useApi<Overview>(clubPath('identities/players/'));
  const [open, setOpen] = useState<number | null>(null);
  const [err, setErr] = useState('');
  const players = q.data?.players || [];
  const byId = new Map(players.map((p) => [p.player_id, p]));
  const review = players.flatMap((p) => p.links.filter((l) => l.status === 'suggested').map((l) => ({ link: l, player: p })));
  const opened = open != null ? players.flatMap((p) => p.links.map((l) => ({ link: l, player: p }))).find((x) => x.link.id === open) : undefined;

  const act = (id: number, op: 'confirm' | 'reject' | 'relink', playerId?: number) => {
    setErr('');
    api(clubPath(`identities/${id}/${op}/`), { method: 'POST', body: playerId ? JSON.stringify({ player_id: playerId }) : undefined })
      .then(() => { setOpen(null); q.reload(); })
      .catch((e: ApiError) => setErr(e.detail));
  };

  return (
    <>
      <header className="top"><Link to="/players" className="muted">{t('nav_players')}</Link><span className="faint">/</span><span>{t('src_title')}</span></header>
      <div className="page">
        <h1>{t('src_title')}</h1>
        <p className="muted" style={{ marginTop: -8, maxWidth: 720 }}>{t('src_sub')}</p>
        {err && <div role="alert" style={{ color: 'var(--red)' }}>{err}</div>}
        <State loading={q.loading} error={q.error} onRetry={q.reload}>
          {opened && (
            <section className="card" style={{ borderColor: 'var(--accent)' }}>
              <div className="head"><h2>{label(opened.link.provider)}: {opened.link.external_name || opened.link.external_id}</h2>
                <button className="pill" onClick={() => setOpen(null)}>{t('src_close')}</button></div>
              <LinkCard link={opened.link} player={opened.player} players={players} byId={byId} act={act} />
            </section>
          )}
          {review.length > 0 ? (
            <section className="card">
              <div className="head"><h2>{t('src_review_title')}</h2><span className="badge" style={{ background: 'rgba(232,89,12,0.15)', color: 'var(--accent-text)' }}>{review.length}</span></div>
              <span className="small muted">{t('src_review_hint')}</span>
              {review.map(({ link, player }) => (
                <div key={link.id} style={{ borderTop: '1px solid var(--line-soft)', paddingTop: 14 }}>
                  <LinkCard link={link} player={player} players={players} byId={byId} act={act} />
                </div>
              ))}
            </section>
          ) : (
            <div className="row small" style={{ color: 'var(--green)' }}><span className="dot" style={{ background: 'var(--green)' }} />{t('src_all_ok')}</div>
          )}
          <section className="card">
            <h2>{t('src_table')}</h2>
            <div className="scroll">
              <table>
                <thead><tr><th style={{ width: 48 }}>#</th><th>{t('nav_players')}</th>
                  {q.data?.providers.map((p) => <th key={p}>{label(p)}</th>)}</tr></thead>
                <tbody>
                  {players.map((p) => (
                    <tr key={p.player_id}>
                      <td className="num muted">{p.shirt_number ?? '—'}</td>
                      <td><Link to={`/players/${p.player_id}`}><b style={{ fontWeight: 500 }}>{p.name}</b></Link>
                        {p.date_of_birth && <span className="small faint"> · {t('src_dob')} {day(p.date_of_birth, { day: '2-digit', month: '2-digit', year: 'numeric' })}</span>}</td>
                      {q.data?.providers.map((prov) => {
                        const l = p.links.find((x) => x.provider === prov);
                        if (!l) return <td key={prov} className="faint">—</td>;
                        return (
                          <td key={prov}>
                            <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                              <button className="linkbtn" title={`${t('src_change')} · ID ${l.external_id}`} onClick={() => setOpen(l.id)}>
                                {l.external_name || l.external_id}
                                <span className="small faint"> · {shortId(l.external_id)}</span>
                              </button>
                              {l.status === 'suggested' && <button className="pill" style={{ color: 'var(--accent-text)', borderColor: 'var(--accent)', padding: '2px 10px' }} onClick={() => setOpen(l.id)}>{t('src_check')}</button>}
                            </span>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </State>
      </div>
    </>
  );
}

function LinkCard({ link, player, players, byId, act }: {
  link: SrcLink; player: SrcPlayer; players: SrcPlayer[]; byId: Map<number, SrcPlayer>;
  act: (id: number, op: 'confirm' | 'reject' | 'relink', playerId?: number) => void;
}) {
  const [picking, setPicking] = useState(false);
  const [target, setTarget] = useState<number | ''>('');
  // Only players with no ID from this system yet can take this link.
  const free = players.filter((p) => p.player_id !== player.player_id && !p.links.some((l) => l.provider === link.provider));
  const maybe = link.possible_duplicates.map((id) => byId.get(id)).filter((p): p is SrcPlayer => !!p && free.includes(p));
  const why = link.method === 'created' ? t('src_why_ambiguous')
    : link.method === 'fuzzy' ? t('src_why_fuzzy', { v: Math.round(link.confidence * 100) }) : '';
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div className="row" style={{ gap: 10 }}>
        <span className="tag" style={{ background: 'rgba(var(--fg-rgb),0.08)' }}>{label(link.provider)}</span>
        <b style={{ fontWeight: 500 }}>{link.external_name || '—'}</b>
        <span className="small faint">ID {shortId(link.external_id)}{link.date_of_birth ? ` · ${t('src_dob')} ${day(link.date_of_birth, { day: '2-digit', month: '2-digit', year: 'numeric' })}` : ''}</span>
      </div>
      {why && link.status === 'suggested' && <span className="small muted">{why}</span>}
      <span className="small">{t('src_linked_to')}: <Link to={`/players/${player.player_id}`}><b style={{ fontWeight: 500 }}>{who(player)}</b></Link></span>
      {maybe.length > 0 && (
        <div className="row small" style={{ gap: 8 }}>
          <span className="muted">{t('src_maybe')}</span>
          {maybe.map((p) => <button key={p.player_id} className="pill" onClick={() => act(link.id, 'relink', p.player_id)}>{who(p)}</button>)}
        </div>
      )}
      <div className="row" style={{ gap: 8 }}>
        {link.status === 'suggested' && <button className="btn" onClick={() => act(link.id, 'confirm')}>{link.method === 'created' ? t('src_yes_new') : t('src_yes')}</button>}
        {link.method !== 'created' && <button className="pill" title={t('src_no_hint')} onClick={() => act(link.id, 'reject')}>{t('src_no')}</button>}
        <button className="pill" aria-pressed={picking} onClick={() => setPicking(!picking)}>{t('src_other')}</button>
      </div>
      {picking && (
        <div className="row" style={{ gap: 8 }}>
          <select className="input" aria-label={t('src_pick')} value={target} onChange={(e) => setTarget(e.target.value ? Number(e.target.value) : '')}>
            <option value="">{t('src_pick')}</option>
            {free.map((p) => <option key={p.player_id} value={p.player_id}>{who(p)}</option>)}
          </select>
          <button className="btn" disabled={!target} onClick={() => target && act(link.id, 'relink', target)}>{t('src_move')}</button>
        </div>
      )}
    </div>
  );
}
