/**
 * Commercial Plan, Organization Branding & Team Invite Modal
 * Surfaces Free vs Founding Pilot ($199/mo) vs Pro ($149/mo) vs Firm ($499/mo),
 * white-label PDF branding settings, and 7-day team invite links.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useState } from 'react';
import { worldApi } from '../api';
import type { BillingPlanInfo, WorkspaceUser } from '../types';

interface PricingUpgradeModalProps {
  currentUser: WorkspaceUser | null;
  onUserUpdated: (user: WorkspaceUser) => void;
  onRequireAuth: () => void;
  onClose: () => void;
}

export function PricingUpgradeModal({
  currentUser,
  onUserUpdated,
  onRequireAuth,
  onClose,
}: PricingUpgradeModalProps) {
  const [plans, setPlans] = useState<BillingPlanInfo[]>([]);
  const [brandName, setBrandName] = useState(currentUser?.brand_display_name || currentUser?.org_name || '');
  const [brandLogoUrl, setBrandLogoUrl] = useState(currentUser?.brand_logo_url || '');
  const [brandAccentHex, setBrandAccentHex] = useState(currentUser?.brand_accent_hex || '#1d4ed8');
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteCode, setInviteCode] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    worldApi
      .getBillingPlans()
      .then((res) => setPlans(res.plans))
      .catch(() => {});
  }, []);

  async function handleCheckout(tier: 'pilot' | 'pro' | 'firm') {
    if (!currentUser) {
      onRequireAuth();
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await worldApi.createCheckoutSession(tier);
      if (res.checkout_url) {
        window.location.href = res.checkout_url;
      } else {
        setNotice(res.message || 'Contact founders to activate this plan.');
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to initiate plan upgrade');
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveBranding(e: React.FormEvent) {
    e.preventDefault();
    if (!brandName.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await worldApi.updateOrgBranding({
        brand_display_name: brandName.trim(),
        brand_logo_url: brandLogoUrl.trim() || null,
        brand_accent_hex: brandAccentHex.trim() || null,
      });
      if (currentUser) {
        onUserUpdated({
          ...currentUser,
          brand_display_name: updated.brand_display_name,
          brand_logo_url: updated.brand_logo_url ?? null,
          brand_accent_hex: updated.brand_accent_hex ?? null,
        });
      }
      setNotice(`White-label branding saved for "${updated.brand_display_name}" on all exported PDFs & shared links.`);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to save branding');
    } finally {
      setBusy(false);
    }
  }

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await worldApi.createOrgInvite(inviteEmail.trim() || undefined);
      setInviteCode(res.invite_code);
      setInviteEmail('');
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to create team invite');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="brief-modal compare-modal" onClick={(e) => e.stopPropagation()}>
        <div className="brief-modal-header">
          <div>
            <h2>Plans, Team Seats &amp; White-Label Branding</h2>
            <p>
              {currentUser
                ? `${currentUser.org_name || 'Workspace'} · Current tier: ${(currentUser.plan_tier || 'free').toUpperCase()} (${currentUser.seat_limit ?? 1} seats)`
                : 'Sign in or create a firm account to unlock private org watchlists, white-label memos, and weekly alerts.'}
            </p>
          </div>
          <button type="button" className="mini-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="nbhd-brief-body" style={{ padding: '14px 18px', gap: 14 }}>
          {error && <div className="error-banner">{error}</div>}
          {notice && (
            <div className="site-verdict-box">
              <strong>Workspace Notice</strong>
              {notice}
            </div>
          )}

          <div className="copilot-citations-grid">
            {plans.map((p) => {
              const isCurrent = (currentUser?.plan_tier || 'free') === p.tier;
              return (
                <div key={p.tier} className="project-card">
                  <div className="record-card-top">
                    <strong>{p.name}</strong>
                    <span className={p.tier === 'pilot' ? 'pill pill-emerald' : 'pill pill-slate'}>
                      {p.price_cad_monthly === 0 ? 'Free' : `$${p.price_cad_monthly} CAD/mo`}
                    </span>
                  </div>
                  <div className="record-meta">{p.seat_limit} team {p.seat_limit === 1 ? 'seat' : 'seats'}</div>
                  <ul className="mini-list" style={{ marginTop: 4 }}>
                    {p.features.map((f) => (
                      <li key={f} style={{ fontSize: 12 }}>
                        {f}
                      </li>
                    ))}
                  </ul>
                  {p.tier !== 'free' && (
                    <button
                      type="button"
                      className={isCurrent ? 'mini-btn active' : 'civic-btn-primary'}
                      disabled={busy || isCurrent}
                      onClick={() => void handleCheckout(p.tier as 'pilot' | 'pro' | 'firm')}
                    >
                      {isCurrent ? 'Current Plan' : p.tier === 'pilot' ? 'Start Founding Pilot' : `Choose ${p.name}`}
                    </button>
                  )}
                </div>
              );
            })}
          </div>

          {currentUser && (
            <div className="filter-grid-2">
              <form className="project-create-form" onSubmit={(e) => void handleSaveBranding(e)}>
                <strong>White-Label Firm Branding &amp; Logo</strong>
                <input
                  type="text"
                  className="civic-input"
                  placeholder="Your Firm Name (printed on PDF Memos)"
                  value={brandName}
                  onChange={(e) => setBrandName(e.target.value)}
                />
                <div className="filter-grid-2">
                  <label className="feasibility-field">
                    <span>Report Accent Color</span>
                    <input
                      type="color"
                      className="civic-input"
                      style={{ padding: 3, height: 36 }}
                      value={/^#[0-9a-fA-F]{6}$/.test(brandAccentHex) ? brandAccentHex : '#1d4ed8'}
                      onChange={(e) => setBrandAccentHex(e.target.value)}
                    />
                  </label>
                  <label className="feasibility-field">
                    <span>Logo Image (&le;100 KB)</span>
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp,image/svg+xml"
                      className="civic-input"
                      style={{ paddingTop: 5, fontSize: 11.5 }}
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        if (!file) return;
                        if (file.size > 100 * 1024) {
                          setError('Logo image must be under 100 KB.');
                          return;
                        }
                        const reader = new FileReader();
                        reader.onload = () => {
                          if (typeof reader.result === 'string') setBrandLogoUrl(reader.result);
                        };
                        reader.readAsDataURL(file);
                      }}
                    />
                  </label>
                </div>
                <input
                  type="text"
                  className="civic-input"
                  placeholder="Or paste https:// logo URL…"
                  value={brandLogoUrl}
                  onChange={(e) => setBrandLogoUrl(e.target.value)}
                />
                <div className="brand-preview-strip" style={{ borderLeft: `4px solid ${brandAccentHex}` }}>
                  {brandLogoUrl && (brandLogoUrl.startsWith('https://') || brandLogoUrl.startsWith('data:image/')) && (
                    <img src={brandLogoUrl} alt="Logo preview" style={{ height: 22, maxWidth: 64, objectFit: 'contain' }} />
                  )}
                  <span style={{ fontWeight: 700, color: brandAccentHex }}>{brandName || 'Your Firm Name'}</span>
                </div>
                <button type="submit" className="mini-btn active" disabled={busy || !brandName.trim()}>
                  Save Firm Branding
                </button>
              </form>

              <form className="project-create-form" onSubmit={(e) => void handleInvite(e)}>
                <strong>Invite Team Member ({currentUser.seat_limit ?? 3} max seats)</strong>
                <input
                  type="email"
                  className="civic-input"
                  placeholder="Colleague email (optional)"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                />
                <button type="submit" className="mini-btn active" disabled={busy}>
                  Generate 7-Day Invite Code
                </button>
                {inviteCode && (
                  <div className="record-meta">
                    Invite Code: <code>{inviteCode}</code>
                  </div>
                )}
              </form>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
