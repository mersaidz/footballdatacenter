// One broken card must not blank the whole app: the page shows what happened and the menu stays usable.
import { Component, ReactNode } from 'react';
import { t } from '../i18n';

export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error) { console.error(error); }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page">
        <section className="card" role="alert">
          <h2>{t('crash_title')}</h2>
          <span className="small muted">{t('crash_hint')}</span>
          <code className="small muted" style={{ whiteSpace: 'pre-wrap' }}>{this.state.error.message}</code>
          <div className="row"><button className="btn" onClick={() => window.location.reload()}>{t('crash_reload')}</button></div>
        </section>
      </div>
    );
  }
}
