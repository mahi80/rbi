/**
 * Root error boundary — catches uncaught errors in any descendant React
 * component and shows a fallback UI instead of a blank white screen.
 * Wired in main.tsx around the entire <App /> tree.
 *
 * v58.5 — added per the code-quality sweep finding "page-level error
 * boundaries missing — a hook crash crashes the entire page". Banking
 * customers in particular hate "white-screen of death" UX; a fallback
 * with a Retry button + the ability to see the error message is the
 * minimum-viable safety net.
 *
 * Errors are also logged to the browser console with a clear prefix
 * so an operator can surface them in DevTools without digging through
 * minified stack traces. The fallback state stores the error so the
 * user can see what happened — important for production support.
 */
import React from 'react';

interface Props {
  children: React.ReactNode;
}

interface State {
  error: Error | null;
  info: React.ErrorInfo | null;
}

export class RootErrorBoundary extends React.Component<Props, State> {
  state: State = { error: null, info: null };

  static getDerivedStateFromError(error: Error): State {
    return { error, info: null };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    // eslint-disable-next-line no-console
    console.error('[ACP-RootErrorBoundary]', error, info);
    this.setState({ error, info });
  }

  reset = (): void => {
    this.setState({ error: null, info: null });
  };

  render(): React.ReactNode {
    if (!this.state.error) return this.props.children;

    return (
      <div
        role="alert"
        style={{
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: '#fafbfc',
          padding: 24,
          fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
        }}
      >
        <div
          style={{
            maxWidth: 560,
            background: '#fff',
            border: '1px solid #fecaca',
            borderLeft: '4px solid #dc2626',
            borderRadius: 12,
            padding: '24px 28px',
            boxShadow: '0 4px 14px rgba(15, 23, 42, 0.08)',
          }}
        >
          <div style={{ fontSize: 14, fontWeight: 700, color: '#991b1b', marginBottom: 8 }}>
            Something went wrong on this page.
          </div>
          <div style={{ fontSize: 12, color: '#475569', lineHeight: 1.6, marginBottom: 12 }}>
            The dashboard caught an uncaught error before it could crash the whole app.
            Try clicking <strong>Retry</strong> below; if it keeps happening, hit
            <strong> Reload</strong> or send the message to your platform admin.
          </div>
          <div
            style={{
              fontSize: 11,
              fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
              color: '#7f1d1d',
              background: '#fef2f2',
              padding: '8px 10px',
              borderRadius: 8,
              marginBottom: 14,
              wordBreak: 'break-word',
            }}
          >
            {this.state.error.message || String(this.state.error)}
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              onClick={this.reset}
              style={{
                background: '#16a34a',
                color: '#fff',
                border: 'none',
                borderRadius: 8,
                padding: '8px 16px',
                fontSize: 12,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Retry
            </button>
            <button
              onClick={() => window.location.reload()}
              style={{
                background: '#fff',
                color: '#0f172a',
                border: '1px solid #cbd5e1',
                borderRadius: 8,
                padding: '8px 16px',
                fontSize: 12,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Reload
            </button>
          </div>
        </div>
      </div>
    );
  }
}
