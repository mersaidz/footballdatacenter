// The player's side: one page on his phone, opened from a personal link. No login, no app store.
import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { CheckinValues, Questionnaire, RpePicker } from '../components/Checkin';
import { day, getLang, LANGS, Lang, setLang, t } from '../i18n';
import { DEMO, demoFetch } from '../demo';

interface Home {
  player: { name: string; first_name: string; shirt_number: number | null; club: string };
  today: string; checkin: CheckinValues | null; rpe_today: number | null;
  sessions: { id: number; date: string; name: string; md: string; type: string; rpe: number | null }[];
  schedule?: { date: string; time: string | null; place: string; kind: string; md: string; note: string }[];
}

async function call<T>(token: string, path: string, body?: unknown): Promise<T> {
  if (DEMO) return demoFetch<T>(`p/${token}/${path}`, body ? { method: 'POST', body: JSON.stringify(body) } : {});
  const r = await fetch(`/api/p/${encodeURIComponent(token)}/${path}?lang=${getLang()}`, {
    method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json', 'Accept-Language': getLang() },
    body: body ? JSON.stringify(body) : undefined,
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || Object.values(d).flat().join(' ') || r.statusText);
  return d as T;
}

interface Device { provider: 'whoop' | 'oura'; configured: boolean; connected: boolean; last_sync_at: string | null; needs_reconnect: boolean }

/** Whoop / Oura: the player connects his own device; the consent happens on the provider's page. */
function Devices({ token }: { token: string }) {
  const [list, setList] = useState<Device[] | null>(null);
  const [busy, setBusy] = useState('');
  const load = () => call<{ devices: Device[] }>(token, 'wearables/').then((d) => setList(d.devices)).catch(() => setList([]));
  useEffect(() => { load(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  const offered = (list || []).filter((d) => d.configured || d.connected);
  if (!offered.length) return null;
  const connect = async (p: string) => {
    setBusy(p);
    try { const r = await call<{ url: string }>(token, `wearables/${p}/connect/`, {}); window.location.href = r.url; }
    catch { setBusy(''); }
  };
  const disconnect = async (p: string) => {
    if (!window.confirm(t('pa_dev_off_q'))) return;
    setBusy(p); try { await call(token, `wearables/${p}/disconnect/`, {}); await load(); } finally { setBusy(''); }
  };
  return (
    <section className="card">
      <div className="head"><h2>{t('pa_devices')}</h2></div>
      {offered.map((d) => (
        <div key={d.provider} className="row" style={{ justifyContent: 'space-between', borderTop: '1px solid var(--line-soft)', paddingTop: 10 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <b style={{ fontWeight: 600 }}>{d.provider === 'whoop' ? 'Whoop' : 'Oura'}</b>
            <span className="small muted">{d.connected ? (d.needs_reconnect ? t('pa_dev_reconnect') : d.last_sync_at ? t('pa_dev_synced', { d: day(d.last_sync_at.slice(0, 10)) }) : t('pa_dev_on')) : t('pa_dev_off')}</span>
          </div>
          {d.connected && !d.needs_reconnect
            ? <button className="pill" disabled={!!busy} onClick={() => disconnect(d.provider)}>{t('pa_dev_disconnect')}</button>
            : <button className="btn" disabled={!!busy} onClick={() => connect(d.provider)}>{t('pa_dev_connect')}</button>}
        </div>
      ))}
      <p className="faint small" style={{ margin: 0 }}>{t('pa_dev_hint')}</p>
    </section>
  );
}

/** "Add to Home Screen" should reopen this player's page, not the staff app. */
function useInstallable(token: string, name: string | undefined) {
  useEffect(() => {
    if (!name) return;
    const add = (tag: string, attrs: Record<string, string>) => {
      const el = document.createElement(tag); Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
      el.setAttribute('data-player', '1'); document.head.appendChild(el);
    };
    add('link', { rel: 'manifest', href: `/api/p/${encodeURIComponent(token)}/manifest/` });
    add('meta', { name: 'apple-mobile-web-app-capable', content: 'yes' });
    add('meta', { name: 'apple-mobile-web-app-title', content: 'FDC' });
    add('meta', { name: 'theme-color', content: '#0F1115' });
    add('link', { rel: 'apple-touch-icon', href: '/static/icon-192.png' });
    document.title = `FDC · ${name}`;
    return () => document.querySelectorAll('[data-player]').forEach((el) => el.remove());
  }, [token, name]);
}

export default function PlayerApp() {
  const { token = '' } = useParams();
  const [home, setHome] = useState<Home | null>(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [rpeMsg, setRpeMsg] = useState('');
  const [, setLangTick] = useState(0);
  const load = () => call<Home>(token, '').then((h) => { setHome(h); setErr(''); }).catch((e: Error) => setErr(e.message));
  useEffect(() => { load(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  useInstallable(token, home?.player.first_name);

  const sendCheckin = async (v: CheckinValues) => {
    setBusy(true);
    try { await call(token, 'checkin/', v); setEditing(false); if (DEMO) setHome((h) => h && { ...h, checkin: v }); else await load(); window.scrollTo({ top: 0, behavior: 'smooth' }); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const sendRpe = async (rpe: number, sessionId?: number) => {
    setBusy(true);
    try { await call(token, 'rpe/', sessionId ? { session_id: sessionId, rpe } : { rpe }); setRpeMsg(t('rpe_saved', { v: rpe })); if (DEMO) setHome((h) => h && { ...h, rpe_today: rpe }); else await load(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const changeLang = (l: Lang) => { setLang(l); document.documentElement.lang = l; setLangTick((x) => x + 1); };
  if (err && !home) return <div className="pa"><div className="card" role="alert" style={{ marginTop: 40 }}>{err}</div></div>;
  if (!home) return <div className="pa"><div className="state">{t('loading')}</div></div>;
  const toRate = home.sessions.length ? home.sessions : null;
  return (
    <div className="pa">
      <header className="row" style={{ justifyContent: 'space-between', flexWrap: 'nowrap' }}>
        <span className="small muted">{home.player.club}</span>
        <div className="seg" role="group" aria-label={t('language')}>
          {LANGS.map((l) => <button key={l.code} type="button" aria-pressed={getLang() === l.code} onClick={() => changeLang(l.code)}>{l.label}</button>)}
        </div>
      </header>
      <div>
        <h1 style={{ fontSize: 26 }}>{t('pa_hello', { n: home.player.first_name })}</h1>
        <p className="muted" style={{ margin: '6px 0 0', lineHeight: 1.5 }}>{day(home.today, { weekday: 'long', day: 'numeric', month: 'long' })}</p>
      </div>
      {err && <div role="alert" className="notice" style={{ borderColor: 'var(--red)' }}>{err}</div>}

      <section className="card">
        <div className="head"><h2>{t('pa_morning')}</h2>{home.checkin && !editing && <span className="badge" style={{ color: 'var(--green)', background: 'rgba(74,222,128,0.1)' }}>✓</span>}</div>
        {home.checkin && !editing ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <p style={{ margin: 0, fontSize: 16 }}>{t('pa_thanks')}</p>
            <button className="pill" style={{ alignSelf: 'flex-start' }} onClick={() => setEditing(true)}>{t('pa_edit')}</button>
          </div>
        ) : (
          <>
            <p className="muted small" style={{ margin: 0, lineHeight: 1.5 }}>{t('pa_intro')}</p>
            <Questionnaire initial={home.checkin} onSubmit={sendCheckin} busy={busy} big />
            <p className="faint small" style={{ margin: 0, lineHeight: 1.5 }}>{t('pa_private')}</p>
          </>
        )}
      </section>

      <section className="card">
        <div className="head"><h2>{t('pa_after')}</h2></div>
        {(toRate || [null]).map((s) => {
          const value = s ? s.rpe : home.rpe_today;
          return (
            <div key={s ? s.id : 'today'} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div><b style={{ fontWeight: 500 }}>{s ? (s.date === home.today ? t('rpe_today') : `${s.name} · ${day(s.date)}`) : t('rpe_today')}</b>
                <div className="small muted">{t('rpe_q')}</div></div>
              <RpePicker value={value} busy={busy} onPick={(r) => sendRpe(r, s?.id)} />
            </div>
          );
        })}
        {rpeMsg && <div role="status" className="small" style={{ color: 'var(--green)' }}>{rpeMsg}</div>}
        <p className="faint small" style={{ margin: 0 }}>{t('rpe_hint')}</p>
      </section>
      {home.schedule && home.schedule.length > 0 && (
        <section className="card">
          <div className="head"><h2>{t('pa_schedule')}</h2></div>
          {home.schedule.map((s) => (
            <div key={s.date + (s.time || '')} style={{ display: 'flex', gap: 12, borderTop: '1px solid var(--line-soft)', paddingTop: 10 }}>
              <div style={{ width: 64, flexShrink: 0 }}><b style={{ fontWeight: 600 }}>{day(s.date, { weekday: 'short' })}</b><div className="small muted">{day(s.date)}</div></div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                <span>{t(`pk_${s.kind}` as never)}{s.time ? ` · ${s.time}` : ''}{s.md ? <span className="small faint"> · {s.md}</span> : null}</span>
                {s.place && <span className="small muted">{s.place}</span>}
                {s.note && <span className="small">{s.note}</span>}
              </div>
            </div>
          ))}
        </section>
      )}
      <Devices token={token} />
      <p className="faint small" style={{ textAlign: 'center', lineHeight: 1.5 }}>{t('pa_install')}</p>
    </div>
  );
}
