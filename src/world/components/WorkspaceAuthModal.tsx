/**
 * Lightweight Workspace Account Modal (Sign In / Register / Sign Out)
 * Enables private personal watchlists alongside shared team projects.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useState } from 'react';
import { worldApi } from '../api';
import type { WorkspaceUser } from '../types';

interface WorkspaceAuthModalProps {
  currentUser: WorkspaceUser | null;
  onAuthChanged: (user: WorkspaceUser | null) => void;
  onOpenPricing?: () => void;
  onClose: () => void;
}

export function WorkspaceAuthModal({
  currentUser,
  onAuthChanged,
  onOpenPricing,
  onClose,
}: WorkspaceAuthModalProps) {
  const [mode, setMode] = useState<'login' | 'register' | 'reset'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [orgName, setOrgName] = useState('');
  const [inviteCode, setInviteCode] = useState('');
  const [role, setRole] = useState<'planner' | 'developer' | 'resident'>('planner');
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      if (mode === 'reset') {
        await worldApi.requestPasswordReset(email);
        setNotice('If an account exists for that email, a reset token has been generated.');
        return;
      }
      const res =
        mode === 'login'
          ? await worldApi.login({ email, password })
          : await worldApi.register({
              email,
              password,
              display_name: displayName,
              role,
              org_name: orgName.trim() || undefined,
              invite_code: inviteCode.trim() || undefined,
            });
      onAuthChanged(res.user);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLogout() {
    setSubmitting(true);
    try {
      await worldApi.logout();
      onAuthChanged(null);
      onClose();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="brief-modal byon-modal" onClick={(e) => e.stopPropagation()}>
        <div className="brief-modal-header">
          <div>
            <h2>Workspace Account</h2>
            <p>Sign in to save private project watchlists or collaborate on shared team folders.</p>
          </div>
          <button type="button" className="mini-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="byon-modal-body">
          {currentUser ? (
            <div className="project-card">
              <div className="record-card-top">
                <strong>{currentUser.display_name}</strong>
                <span className="pill pill-emerald">
                  {(currentUser.plan_tier || 'free').toUpperCase()} · {currentUser.role.toUpperCase()}
                </span>
              </div>
              <div className="record-meta">
                {currentUser.email}
                {currentUser.org_name ? ` · ${currentUser.org_name}` : ''}
              </div>
              <p className="record-desc">
                Signed in. You can create <strong>Firm / Org Only</strong> and <strong>Private</strong> watchlists and
                export white-labeled Pre-Application Memos.
              </p>
              <div className="inline-actions">
                {onOpenPricing && (
                  <button
                    type="button"
                    className="mini-btn active"
                    onClick={() => {
                      onClose();
                      onOpenPricing();
                    }}
                  >
                    Plans, Branding &amp; Team Invites
                  </button>
                )}
                <button
                  type="button"
                  className="mini-btn"
                  disabled={submitting}
                  onClick={() => void handleLogout()}
                >
                  Sign Out
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="segmented-group full-width-seg">
                <button
                  type="button"
                  className={mode === 'login' ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => setMode('login')}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  className={mode === 'register' ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => setMode('register')}
                >
                  Create Account
                </button>
                <button
                  type="button"
                  className={mode === 'reset' ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => setMode('reset')}
                >
                  Reset Password
                </button>
              </div>

              {error && <div className="error-banner">{error}</div>}
              {notice && <div className="site-verdict-box">{notice}</div>}

              <form className="project-create-form" onSubmit={(e) => void handleSubmit(e)}>
                {mode === 'register' && (
                  <>
                    <input
                      type="text"
                      className="civic-input"
                      placeholder="Full name (e.g. Alex Chen)"
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      required
                    />
                    <div className="filter-grid-2">
                      <input
                        type="text"
                        className="civic-input"
                        placeholder="Firm / Org Name (optional)"
                        value={orgName}
                        onChange={(e) => setOrgName(e.target.value)}
                      />
                      <input
                        type="text"
                        className="civic-input"
                        placeholder="Invite Code (optional)"
                        value={inviteCode}
                        onChange={(e) => setInviteCode(e.target.value)}
                      />
                    </div>
                    <select
                      className="civic-select"
                      value={role}
                      onChange={(e) => setRole(e.target.value as 'planner' | 'developer' | 'resident')}
                      aria-label="Account role"
                    >
                      <option value="planner">Municipal / Urban Planner</option>
                      <option value="developer">Real Estate Developer / Architect</option>
                      <option value="resident">Resident / Community Advocate</option>
                    </select>
                  </>
                )}
                <input
                  type="email"
                  className="civic-input"
                  placeholder="Email address"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
                {mode !== 'reset' && (
                  <input
                    type="password"
                    className="civic-input"
                    placeholder={mode === 'register' ? 'Password (min 8 chars)' : 'Password'}
                    minLength={mode === 'register' ? 8 : 1}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                )}
                <button type="submit" className="civic-btn-primary" disabled={submitting}>
                  {submitting
                    ? 'Please wait…'
                    : mode === 'login'
                      ? 'Sign In'
                      : mode === 'reset'
                        ? 'Request Reset Token'
                        : 'Create Workspace Account'}
                </button>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
