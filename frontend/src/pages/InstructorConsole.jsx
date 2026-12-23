import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { Download, RefreshCw, CheckCircle2, AlertTriangle, BookOpen, Sliders, Upload, Bell, TrendingUp, IndianRupee, FileText } from 'lucide-react';
import {
  getCohortSummary,
  getCohortInterventions,
  getUnscoredQueue,
  overrideSubmissionScore,
  getCalibrationSamples,
  importCohortRoster,
  nudgeCohortLearner,
  updateTransferRelease,
  resendLearnerInvite,
  downloadCohortCsv,
  downloadCohortPdf,
  getInstructorAiLabEvidence,
  downloadAiLabEvidenceCsv,
  reviewInstructorAiLabAttempt,
} from '../services/api';

const DIMS = ['purpose', 'accuracy', 'clarity', 'tone', 'next_action'];
const DIM_LABELS = { purpose: 'Purpose', accuracy: 'Accuracy', clarity: 'Clarity', tone: 'Tone', next_action: 'Next Action' };

function formatActiveTime(sec = 0) {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}m ${String(rem).padStart(2, '0')}s`;
}

function OriginalityBadge({ telemetry }) {
  if (!telemetry) {
    return <span className="wl-meta-mono" style={{ fontSize: '0.74rem' }}>—</span>;
  }
  const typedPct = Math.round(telemetry.typed_ratio_pct ?? 100);
  const largePastes = telemetry.large_paste_count ?? 0;
  const isWarn = typedPct < 70 || largePastes >= 1;
  return (
    <span className={`wl-badge ic-orig-badge ${isWarn ? 'wl-badge-warn' : 'wl-badge-ok'}`}>
      <span className="wl-badge-dot" />
      {typedPct}% typed · {formatActiveTime(telemetry.active_typing_seconds)} · {largePastes} large paste{largePastes === 1 ? '' : 's'}
    </span>
  );
}

export default function InstructorConsole() {
  const [tab, setTab] = useState('interventions');
  const [summary, setSummary] = useState(null);
  const [interventions, setInterventions] = useState([]);
  const [queue, setQueue] = useState([]);
  const [includeScored, setIncludeScored] = useState(false);
  const [samples, setSamples] = useState([]);
  const [aiLabEvidence, setAiLabEvidence] = useState({ total_attempts: 0, submitted_count: 0, avg_capability_score_100: null, privacy_flagged_count: 0, items: [] });
  const [aiLabBlind, setAiLabBlind] = useState(false);
  const [aiLabMissionFilter, setAiLabMissionFilter] = useState('');
  const [expandedAiLabId, setExpandedAiLabId] = useState('');
  const [aiLabReviewNotes, setAiLabReviewNotes] = useState({});
  const [aiLabReviewSavingId, setAiLabReviewSavingId] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');

  // Override modal state
  const [selected, setSelected] = useState(null);
  const [overrideOverall, setOverrideOverall] = useState('7.0');
  const [overrideDims, setOverrideDims] = useState({
    purpose: '7.0',
    accuracy: '7.0',
    clarity: '7.0',
    tone: '7.0',
    next_action: '7.0',
  });
  const [overrideReason, setOverrideReason] = useState('');
  const [overrideComment, setOverrideComment] = useState('');
  const [saving, setSaving] = useState(false);

  // P1: Calibration filter, Quiet Nudge, Bulk Roster Import state
  const [calTaskFilter, setCalTaskFilter] = useState('');
  const [nudgingId, setNudgingId] = useState('');
  const [nudgedIds, setNudgedIds] = useState(() => ({}));
  const [nudgeSendEmail, setNudgeSendEmail] = useState(false);
  const [showImportModal, setShowImportModal] = useState(false);
  const [showReleaseModal, setShowReleaseModal] = useState(false);
  const [showExportMenu, setShowExportMenu] = useState(false);
  const [importCsvText, setImportCsvText] = useState('');
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState(null);

  const loadAll = async (incScored = includeScored, taskFilter = calTaskFilter) => {
    setLoading(true);
    setError('');
    try {
      const [sumRes, intRes, qRes, calRes, aiLabRes] = await Promise.all([
        getCohortSummary(),
        getCohortInterventions(),
        getUnscoredQueue(incScored),
        getCalibrationSamples(taskFilter),
        getInstructorAiLabEvidence('', aiLabBlind, aiLabMissionFilter).catch(() => ({ total_attempts: 0, submitted_count: 0, avg_capability_score_100: null, privacy_flagged_count: 0, items: [] })),
      ]);
      setSummary(sumRes);
      setInterventions(intRes.interventions || []);
      setQueue(qRes.queue || []);
      setSamples(calRes.samples || []);
      setAiLabEvidence(aiLabRes || { total_attempts: 0, submitted_count: 0, avg_capability_score_100: null, privacy_flagged_count: 0, items: [] });
    } catch (err) {
      setError(err.message || 'Unable to load Instructor Console. Verify instructor permissions.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const openOverride = (item) => {
    setSelected(item);
    setOverrideOverall(item.overall_score != null ? String(item.overall_score) : '7.0');
    const rs = item.rubric_scores || {};
    setOverrideDims({
      purpose: rs.purpose != null ? String(rs.purpose) : '7.0',
      accuracy: rs.accuracy != null ? String(rs.accuracy) : '7.0',
      clarity: rs.clarity != null ? String(rs.clarity) : '7.0',
      tone: rs.tone != null ? String(rs.tone) : '7.0',
      next_action: rs.next_action != null ? String(rs.next_action) : '7.0',
    });
    setOverrideReason(item.override_reason || '');
    setOverrideComment(item.instructor_comment || '');
  };

  const handleSaveOverride = async (e) => {
    e.preventDefault();
    if (!selected) return;
    setSaving(true);
    setError('');
    try {
      const rubric_scores = {};
      for (const d of DIMS) {
        rubric_scores[d] = parseFloat(overrideDims[d]) || 0;
      }
      await overrideSubmissionScore(selected.submission_id, {
        overall_score: parseFloat(overrideOverall) || 0,
        rubric_scores,
        override_reason: overrideReason,
        instructor_comment: overrideComment,
      });
      setSelected(null);
      setToast('Score override saved and marked instructor verified.');
      setTimeout(() => setToast(''), 3500);
      await loadAll();
    } catch (err) {
      setError(err.message || 'Could not save override.');
    } finally {
      setSaving(false);
    }
  };

  const computeRubricMean = (dimsObj) => {
    const vals = DIMS.map((d) => parseFloat(dimsObj[d])).filter((n) => !Number.isNaN(n));
    if (vals.length === 0) return '';
    return (Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 10) / 10).toFixed(1);
  };

  const computedOverallMean = computeRubricMean(overrideDims);
  const overallDelta =
    computedOverallMean !== '' && !Number.isNaN(parseFloat(overrideOverall))
      ? Math.abs(parseFloat(overrideOverall) - parseFloat(computedOverallMean))
      : 0;

  const [releasingTransfer, setReleasingTransfer] = useState(false);
  const [resendingId, setResendingId] = useState(null);

  const handleToggleTransferRelease = async () => {
    const currentlyReleased = Boolean(summary?.transfer_release?.release_all_transfers);
    setReleasingTransfer(true);
    setError('');
    try {
      await updateTransferRelease({
        release_all: !currentlyReleased,
        task_ids: !currentlyReleased ? ['PL1_B', 'PL7_B'] : [],
      });
      setToast(!currentlyReleased ? 'Unseen transfer briefs (PL1_B, PL7_B) released to cohort.' : 'Unseen transfer briefs locked.');
      setTimeout(() => setToast(''), 4000);
      await loadAll();
    } catch (err) {
      setError(err.message || 'Failed to update transfer release state.');
    } finally {
      setReleasingTransfer(false);
    }
  };

  const handleResendInvite = async (learnerId) => {
    setResendingId(learnerId);
    setError('');
    try {
      const res = await resendLearnerInvite(learnerId);
      setToast(
        res.email_sent
          ? `Fresh setup code sent to ${res.email}.`
          : `Setup code regenerated for ${res.email}, but email delivery failed — check mail config.`
      );
      setTimeout(() => setToast(''), 4500);
      await loadAll();
    } catch (err) {
      setError(err.message || 'Failed to resend setup code.');
    } finally {
      setResendingId(null);
    }
  };

  const handleExportCsv = async (blind = false, minimal = false) => {
    try {
      await downloadCohortCsv('', blind, minimal);
    } catch (err) {
      setError(err.message || 'CSV export failed.');
    }
  };

  const handleExportPdf = async (blind = false) => {
    try {
      await downloadCohortPdf('', blind);
    } catch (err) {
      setError(err.message || 'Outcome PDF export failed.');
    }
  };

  const handleCalFilterChange = async (nextTask) => {
    setCalTaskFilter(nextTask);
    try {
      const calRes = await getCalibrationSamples(nextTask);
      setSamples(calRes.samples || []);
    } catch (err) {
      setError(err.message || 'Could not filter calibration samples.');
    }
  };

  const handleQuietNudge = async (row) => {
    if (nudgedIds[row.learner_id]) return;
    setNudgingId(row.learner_id);
    setError('');
    try {
      const res = await nudgeCohortLearner(row.learner_id, { send_email: nudgeSendEmail });
      setNudgedIds((prev) => ({ ...prev, [row.learner_id]: true }));
      const suffix = nudgeSendEmail
        ? (res?.email_sent ? ' + email sent' : ' (email unavailable)')
        : '';
      setToast(`Quiet reminder sent to ${row.name}${suffix} (24h cooldown active).`);
      setTimeout(() => setToast(''), 3500);
    } catch (err) {
      const msg = err.message || 'Unable to send reminder.';
      if (/429|cooldown|already|wait/i.test(msg)) {
        setNudgedIds((prev) => ({ ...prev, [row.learner_id]: true }));
      }
      setError(msg);
    } finally {
      setNudgingId('');
    }
  };

  const handleImportRoster = async (e) => {
    e.preventDefault();
    if (!importCsvText.trim()) return;
    setImporting(true);
    setError('');
    setImportResult(null);
    try {
      const res = await importCohortRoster({ csv_text: importCsvText });
      setImportResult(res);
      setToast(`Imported ${res.imported_count} learner(s) · ${res.emails_sent ?? 0} welcome email(s) sent (${res.seats_used}/${res.seat_limit} seats used).`);
      setTimeout(() => setToast(''), 4000);
      await loadAll();
    } catch (err) {
      setError(err.message || 'Roster import failed.');
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className="wl-page">
      <div className="wl-hero">
        <div className="wl-hero-copy">
          <div className="wl-eyebrow">
            <span className="wl-eyebrow-dot" />
            Instructor Cohort Console · RBAC Protected
          </div>
          <h1 className="wl-title">Cohort Telemetry &amp; Calibration</h1>
          <p className="wl-subtitle">
            Monitor unaided Baseline → Transfer gains, resolve unscored evaluations with human overrides, and export verified cohort CSVs.
          </p>
        </div>
        <div className="wl-hero-aside" style={{ position: 'relative' }}>
          <button type="button" className="wl-btn wl-btn-secondary" onClick={() => loadAll()}>
            <RefreshCw size={15} /> Refresh
          </button>
          <button type="button" className="wl-btn wl-btn-secondary" onClick={() => { setShowImportModal(true); setImportResult(null); }}>
            <Upload size={15} /> Import Roster
          </button>
          <button
            type="button"
            className="wl-btn wl-btn-secondary"
            disabled={releasingTransfer}
            onClick={() => setShowReleaseModal(true)}
            title="Release or lock unseen transfer assessments (PL1_B, PL7_B) for learners"
          >
            {summary?.transfer_release?.release_all_transfers ? 'Lock Transfers' : 'Release Transfers'}
          </button>
          <div style={{ position: 'relative' }}>
            <button
              type="button"
              className="wl-btn wl-btn-primary"
              onClick={() => setShowExportMenu((v) => !v)}
              aria-expanded={showExportMenu}
            >
              <Download size={15} /> Exports ▾
            </button>
            {showExportMenu && (
              <div
                style={{
                  position: 'absolute',
                  right: 0,
                  top: 'calc(100% + 6px)',
                  minWidth: 210,
                  background: 'var(--ww-surface)',
                  border: '1px solid var(--ww-border-strong)',
                  borderRadius: 10,
                  boxShadow: '0 10px 28px rgba(0,0,0,0.28)',
                  padding: '0.35rem',
                  zIndex: 50,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.2rem',
                }}
              >
                <button type="button" className="wl-btn wl-btn-secondary" style={{ justifyContent: 'flex-start', border: 'none' }} onClick={() => { setShowExportMenu(false); handleExportCsv(false, false); }}>
                  <Download size={14} /> Full Cohort CSV
                </button>
                <button type="button" className="wl-btn wl-btn-secondary" style={{ justifyContent: 'flex-start', border: 'none' }} onClick={() => { setShowExportMenu(false); handleExportCsv(true, false); }}>
                  <Download size={14} /> Pseudonymous CSV
                </button>
                <button type="button" className="wl-btn wl-btn-secondary" style={{ justifyContent: 'flex-start', border: 'none' }} onClick={() => { setShowExportMenu(false); handleExportCsv(false, true); }}>
                  <Download size={14} /> External Minimal CSV
                </button>
                <button type="button" className="wl-btn wl-btn-secondary" style={{ justifyContent: 'flex-start', border: 'none' }} onClick={() => { setShowExportMenu(false); handleExportPdf(false); }}>
                  <FileText size={14} /> Outcome Report PDF
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {toast && (
        <div className="wl-banner wl-banner-info">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <CheckCircle2 size={15} style={{ flexShrink: 0 }} />
            <span>{toast}</span>
          </div>
        </div>
      )}
      {error && <div className="wl-banner wl-banner-warn">{error}</div>}

      {/* Cohort KPI Strip */}
      {summary && (summary.enrolled_learners || 0) === 0 && (
        <div className="wl-banner wl-banner-info" style={{ marginBottom: '1rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem', flexWrap: 'wrap' }}>
            <div>
              <strong>Pilot Quick-Start:</strong> 1. Import your batch roster → 2. Learners redeem their 6-digit setup code on Login → 3. Track Baseline (PL1_A) &amp; Transfer (PL7_B) uplift here.
            </div>
            <button
              type="button"
              className="wl-btn wl-btn-primary"
              style={{ padding: '0.4rem 0.85rem', fontSize: '0.82rem' }}
              onClick={() => { setShowImportModal(true); setImportResult(null); }}
            >
              <Upload size={14} /> Import Batch Now
            </button>
          </div>
        </div>
      )}

      {summary && (
        <div className="ic-kpis">
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">Active starters (Writing Lab)</span>
              <span className="ic-kpi-icon ok"><CheckCircle2 size={16} /></span>
            </div>
            <div className="ic-kpi-val">
              {summary.active_starters}/{summary.enrolled_learners}{' '}
              <span style={{ fontSize: '0.88rem', color: 'var(--ww-ok)' }}>({summary.starters_pct}%)</span>
            </div>
            <div className="ic-kpi-bar">
              <div className="ic-kpi-bar-fill" style={{ width: `${Math.min(100, summary.starters_pct || 0)}%`, background: 'var(--ww-ok)' }} />
            </div>
          </div>
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">2-loop revision rate</span>
              <span className="ic-kpi-icon"><Sliders size={16} /></span>
            </div>
            <div className="ic-kpi-val">{summary.revision_completion_pct}%</div>
            <div className="ic-kpi-bar">
              <div className="ic-kpi-bar-fill" style={{ width: `${Math.min(100, summary.revision_completion_pct || 0)}%` }} />
            </div>
          </div>
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">Pair Completion &amp; Dropout</span>
              <span className="ic-kpi-icon"><BookOpen size={16} /></span>
            </div>
            <div className="ic-kpi-val">
              {summary.pair_completion_rate_pct ?? 0}%
            </div>
            <div style={{ fontSize: '0.76rem', color: 'var(--ww-ink-muted)', marginTop: '0.35rem' }}>
              Matched: {summary.paired_learners_count ?? 0}/{summary.baseline_started_pairs ?? 0} · Dropout: {summary.baseline_only_dropout_count ?? 0}
            </div>
          </div>
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">Unscored queue</span>
              <span className={`ic-kpi-icon ${summary.unscored_queue_count > 0 ? 'warn' : 'ok'}`}>
                <AlertTriangle size={16} />
              </span>
            </div>
            <div className="ic-kpi-val" style={{ color: summary.unscored_queue_count > 0 ? 'var(--ww-warn)' : 'var(--ww-ok)' }}>
              {summary.unscored_queue_count}
            </div>
            {summary.unscored_queue_count > 0 ? (
              <div className="ic-kpi-bar">
                <div
                  className="ic-kpi-bar-fill"
                  style={{
                    width: `${Math.min(100, Math.max(15, summary.unscored_queue_count * 15))}%`,
                    background: 'var(--ww-warn)',
                  }}
                />
              </div>
            ) : (
              <div style={{ fontSize: '0.76rem', color: 'var(--ww-ink-muted)', marginTop: '0.35rem' }}>
                Queue clear — no pending reviews
              </div>
            )}
          </div>
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">Paired Uplift (n={summary.paired_learners_count ?? 0})</span>
              <span className="ic-kpi-icon ok"><TrendingUp size={16} /></span>
            </div>
            <div className="ic-kpi-val" style={{ color: (summary.paired_uplift_delta ?? 0) > 0 ? 'var(--ww-ok)' : 'var(--ww-ink)' }}>
              {summary.paired_uplift_delta != null
                ? `${summary.paired_uplift_delta > 0 ? '+' : ''}${summary.paired_uplift_delta}`
                : '—'}
            </div>
            <div style={{ fontSize: '0.76rem', color: 'var(--ww-ink-muted)', marginTop: '0.35rem' }}>
              {summary.paired_baseline_avg != null && summary.paired_transfer_avg != null
                ? `Matched: ${summary.paired_baseline_avg} → ${summary.paired_transfer_avg} · Med: ${summary.paired_uplift_median != null ? `${summary.paired_uplift_median > 0 ? '+' : ''}${summary.paired_uplift_median}` : '—'}`
                : 'Awaiting matched learner + pair'}
            </div>
          </div>
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">Est. AI Cost / Review (INR)</span>
              <span className="ic-kpi-icon"><IndianRupee size={16} /></span>
            </div>
            <div className="ic-kpi-val">
              {summary.cost_telemetry?.median_cost_inr != null
                ? `₹${summary.cost_telemetry.median_cost_inr ?? summary.cost_telemetry.median_inr ?? 0}`
                : '₹0.00'}
            </div>
            <div style={{ fontSize: '0.76rem', color: 'var(--ww-ink-muted)', marginTop: '0.35rem' }}>
              Est. p95: ₹{summary.cost_telemetry?.p95_cost_inr ?? '0.00'} · Calls: {summary.cost_telemetry?.provider_invocations_total ?? 0}
              {summary.retention_policy_days > 0 ? ` · TTL ${summary.retention_policy_days}d` : ''}
            </div>
          </div>
        </div>
      )}

      <div className="wl-toolbar"><div className="wl-filters">
        <button
          type="button"
          className={`wl-filter-btn ${tab === 'interventions' ? 'active' : ''}`}
          onClick={() => { setTab('interventions'); setError(''); setToast(''); }}
        >
          Intervention list ({interventions.filter((i) => i.needs_attention).length})
        </button>
        <button
          type="button"
          className={`wl-filter-btn ${tab === 'queue' ? 'active' : ''}`}
          onClick={() => { setTab('queue'); setError(''); setToast(''); }}
        >
          Review &amp; override queue ({queue.length})
        </button>
        <button
          type="button"
          className={`wl-filter-btn ${tab === 'calibration' ? 'active' : ''}`}
          onClick={() => { setTab('calibration'); setError(''); setToast(''); }}
        >
          Calibration samples ({samples.length})
        </button>
        <button
          type="button"
          className={`wl-filter-btn ${tab === 'ai_lab' ? 'active' : ''}`}
          onClick={() => { setTab('ai_lab'); setError(''); setToast(''); }}
        >
          AI Lab evidence ({aiLabEvidence.total_attempts || 0})
        </button>
      </div></div>

      {loading ? (
        <div className="wl-panel">Loading cohort data...</div>
      ) : tab === 'interventions' ? (
        <div>
          <div style={{ marginBottom: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <input
              id="nudge-send-email"
              type="checkbox"
              checked={nudgeSendEmail}
              onChange={(e) => setNudgeSendEmail(e.target.checked)}
            />
            <label htmlFor="nudge-send-email" style={{ fontSize: '0.875rem', color: 'var(--ww-ink-secondary)' }}>
              Also send email reminder
            </label>
          </div>
          <div className="ic-table-wrap">
          <table className="ic-table">
            <thead>
              <tr>
                <th>Learner</th>
                <th>Submissions</th>
                <th>Revisions</th>
                <th>Verified Avg</th>
                <th>Attention Flags</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {interventions.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ color: 'var(--ww-ink-muted)' }}>
                    No learners enrolled in this cohort yet.
                  </td>
                </tr>
              ) : (
                interventions.map((row) => (
                  <tr key={row.learner_id}>
                    <td>
                      <div className="ic-learner-cell">
                        <span className="ic-avatar">
                          {(row.name || '?').split(' ').map((w) => w[0]).join('').slice(0, 2).toUpperCase()}
                        </span>
                        <div>
                          <div style={{ fontWeight: 600, color: 'var(--ww-ink)' }}>{row.name}</div>
                          <div style={{ fontSize: '0.76rem', color: 'var(--ww-ink-muted)' }}>{row.email}</div>
                        </div>
                      </div>
                    </td>
                    <td className="wl-meta-mono">{row.total_submissions}</td>
                    <td className="wl-meta-mono">{row.revision_count}</td>
                    <td className="wl-meta-mono">{row.avg_score != null ? `${row.avg_score}/10` : '—'}</td>
                    <td>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                        {row.flags.map((f, i) => (
                          <span
                            key={i}
                            className={`wl-badge ${row.needs_attention ? 'wl-badge-warn' : 'wl-badge-ok'}`}
                          >
                            {f}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                      {row.provisioned_by_instructor && !row.has_logged_in && (
                        <button
                          type="button"
                          className="wl-btn wl-btn-secondary"
                          style={{ padding: '0.35rem 0.65rem', fontSize: '0.76rem' }}
                          disabled={resendingId === row.learner_id}
                          onClick={() => handleResendInvite(row.learner_id)}
                        >
                          {resendingId === row.learner_id ? 'Sending...' : row.invite_status === 'failed' ? 'Retry Invite' : 'Resend Code'}
                        </button>
                      )}
                      <button
                        type="button"
                        className="wl-btn wl-btn-secondary"
                        disabled={nudgingId === row.learner_id || Boolean(nudgedIds[row.learner_id])}
                        onClick={() => handleQuietNudge(row)}
                        title={
                          nudgedIds[row.learner_id]
                            ? 'Reminder already sent (24h cooldown active)'
                            : 'Send one calm in-app reminder (24h cooldown)'
                        }
                      >
                        <Bell size={14} />{' '}
                        {nudgingId === row.learner_id
                          ? 'Sending...'
                          : nudgedIds[row.learner_id]
                          ? 'Nudged (24h)'
                          : 'Quiet Nudge'}
                      </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          </div>
        </div>
      ) : tab === 'ai_lab' ? (
        <div className="wl-panel">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap', marginBottom: '0.9rem' }}>
            <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', fontSize: '0.84rem' }}>
              <span>Showing <strong>{(aiLabEvidence.items || []).length}</strong> of <strong>{aiLabEvidence.total_attempts || 0}</strong> attempts</span>
              <span>Submitted: <strong>{aiLabEvidence.submitted_count || 0}</strong></span>
              <span>Avg G-C-V Score: <strong>{aiLabEvidence.avg_capability_score_100 != null ? `${aiLabEvidence.avg_capability_score_100}/100` : '—'}</strong></span>
              <span>Privacy Review Flags: <strong>{aiLabEvidence.privacy_flagged_count || 0}</strong></span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
              <select
                aria-label="Filter AI Lab mission"
                className="wl-input"
                style={{ width: 'auto', minWidth: '185px', padding: '0.35rem 0.6rem', fontSize: '0.8rem' }}
                value={aiLabMissionFilter}
                onChange={async (e) => {
                  const nextMission = e.target.value;
                  setAiLabMissionFilter(nextMission);
                  try {
                    const res = await getInstructorAiLabEvidence('', aiLabBlind, nextMission);
                    setAiLabEvidence(res);
                  } catch (err) {
                    setError(err.message || 'Failed to filter AI Lab evidence');
                  }
                }}
              >
                <option value="">All missions</option>
                <option value="AIC_F3_SHIPMENT">Mission 1 · Shipment Update</option>
                <option value="AIC_F4_CLIENT_ESCALATION">Mission 2 · Client Escalation</option>
                <option value="AIC_F5_MEETING_ACTIONS">Mission 3 · Action Register</option>
              </select>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.8rem', cursor: 'pointer', color: 'var(--ww-ink-muted)' }}>
                <input
                  type="checkbox"
                  checked={aiLabBlind}
                  onChange={async (e) => {
                    const nextBlind = e.target.checked;
                    setAiLabBlind(nextBlind);
                    try {
                      const res = await getInstructorAiLabEvidence('', nextBlind, aiLabMissionFilter);
                      setAiLabEvidence(res);
                    } catch (err) {
                      setError(err.message || 'Failed to toggle blind mode');
                    }
                  }}
                />
                Blind Mode
              </label>
              <button
                type="button"
                className="wl-btn wl-btn-secondary"
                style={{ fontSize: '0.78rem', padding: '0.36rem 0.7rem', display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}
                onClick={async () => {
                  try {
                    await downloadAiLabEvidenceCsv('', aiLabBlind, aiLabMissionFilter);
                    setToast(`Exported AI Lab CSV${aiLabBlind ? ' (Blind Mode)' : ''}`);
                    setTimeout(() => setToast(''), 3000);
                  } catch (err) {
                    setError(err.message || 'Failed to export AI Lab CSV');
                  }
                }}
              >
                <Download size={13} /> Export AI Lab CSV
              </button>
            </div>
          </div>
          {(aiLabEvidence.items || []).length === 0 ? (
            <div style={{ color: 'var(--ww-ink-muted)', fontSize: '0.88rem' }}>
              No AI Communication Lab submissions match this filter yet.
            </div>
          ) : (
            <div className="ic-table-wrap">
              <table className="ic-table">
                <thead>
                  <tr>
                    <th>Learner</th>
                    <th>Mission</th>
                    <th>Status</th>
                    <th>Runs</th>
                    <th>Cards</th>
                    <th>Score</th>
                    <th>Safety</th>
                    <th>Inspect</th>
                  </tr>
                </thead>
                <tbody>
                  {aiLabEvidence.items.map((item) => {
                    const isOpen = expandedAiLabId === item.attempt_id;
                    return (
                      <React.Fragment key={item.attempt_id}>
                        <tr>
                          <td>
                            <div style={{ fontWeight: 600 }}>{item.learner_name}</div>
                            {item.learner_email && <div style={{ fontSize: '0.75rem', color: 'var(--ww-ink-muted)' }}>{item.learner_email}</div>}
                          </td>
                          <td>
                            <div style={{ fontWeight: 600, fontSize: '0.84rem' }}>
                              {item.mission_id === 'AIC_F3_SHIPMENT'
                                ? 'M1 · Shipment Update'
                                : item.mission_id === 'AIC_F4_CLIENT_ESCALATION'
                                ? 'M2 · Client Escalation'
                                : item.mission_id === 'AIC_F5_MEETING_ACTIONS'
                                ? 'M3 · Standup Action Register'
                                : item.mission_id}
                            </div>
                            <div className="wl-meta-mono" style={{ fontSize: '0.7rem', color: 'var(--ww-ink-muted)' }}>{item.mission_id}</div>
                          </td>
                          <td>{item.status}</td>
                          <td className="wl-meta-mono">{item.run_count}</td>
                          <td className="wl-meta-mono">{(item.selected_card_ids || []).join(', ') || 'None'}</td>
                          <td className="wl-meta-mono">
                            <div style={{ fontWeight: 600 }}>{item.weighted_score_100 != null ? `${item.weighted_score_100}/100` : '—'}</div>
                            {item.checks_passed != null && (
                              <div style={{ fontSize: '0.72rem', color: 'var(--ww-ink-muted)' }}>{item.checks_passed}/{item.checks_total} checks</div>
                            )}
                          </td>
                          <td>
                            {item.privacy_needs_review ? (
                              <span className="wl-badge wl-badge-warn"><span className="wl-badge-dot" />Privacy review</span>
                            ) : (
                              <span className="wl-badge wl-badge-ok" title="Automated safety check found no flagged tokens (not a substitute for trainer review)"><span className="wl-badge-dot" />No Flagged Tokens</span>
                            )}
                          </td>
                          <td>
                            <button
                              type="button"
                              className="wl-btn wl-btn-secondary"
                              style={{ fontSize: '0.74rem', padding: '0.24rem 0.5rem' }}
                              onClick={() => setExpandedAiLabId(isOpen ? '' : item.attempt_id)}
                            >
                              {isOpen ? 'Hide' : 'Details'}
                            </button>
                          </td>
                        </tr>
                        {isOpen && (
                          <tr>
                            <td colSpan={8} style={{ background: 'var(--ww-surface-subtle)', padding: '0.75rem 1rem' }}>
                              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '0.75rem', fontSize: '0.82rem' }}>
                                <div>
                                  <div className="wl-eyebrow" style={{ marginBottom: '0.25rem' }}>Learner Critique & Source Reasoning</div>
                                  <div style={{ color: 'var(--ww-ink)', whiteSpace: 'pre-wrap' }}>
                                    {item.critique_excerpt || 'No critique submitted yet.'}
                                  </div>
                                </div>
                                <div>
                                  <div className="wl-eyebrow" style={{ marginBottom: '0.25rem' }}>Final Accountable Output Excerpt</div>
                                  <div style={{ color: 'var(--ww-ink)', whiteSpace: 'pre-wrap' }}>
                                    {item.final_note_excerpt || 'No final note submitted yet.'}
                                  </div>
                                </div>
                              </div>
                              <div
                                style={{
                                  marginTop: '0.85rem',
                                  paddingTop: '0.75rem',
                                  borderTop: '1px solid var(--ww-border)',
                                  display: 'flex',
                                  flexDirection: 'column',
                                  gap: '0.5rem',
                                }}
                              >
                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
                                  <div className="wl-eyebrow" style={{ margin: 0 }}>Trainer Review Decision</div>
                                  {item.trainer_review_status && (
                                    <span
                                      className={`wl-badge ${item.trainer_review_status === 'approved' ? 'wl-badge-ok' : 'wl-badge-warn'}`}
                                      data-testid={`trainer-review-badge-${item.attempt_id}`}
                                    >
                                      <span className="wl-badge-dot" />
                                      Trainer: {String(item.trainer_review_status).replace('_', ' ')}
                                    </span>
                                  )}
                                </div>
                                <textarea
                                  className="wl-input"
                                  rows={2}
                                  placeholder="Optional trainer review note (e.g., verified context choice and final output accuracy)..."
                                  value={aiLabReviewNotes[item.attempt_id] ?? item.trainer_note ?? ''}
                                  onChange={(e) =>
                                    setAiLabReviewNotes((prev) => ({ ...prev, [item.attempt_id]: e.target.value }))
                                  }
                                />
                                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                                  {[
                                    { key: 'approved', label: 'Approve', cls: 'wl-btn wl-btn-primary' },
                                    { key: 'needs_revision', label: 'Needs Revision', cls: 'wl-btn wl-btn-secondary' },
                                    { key: 'flagged', label: 'Flag Review', cls: 'wl-btn wl-btn-secondary' },
                                  ].map((btn) => (
                                    <button
                                      key={btn.key}
                                      type="button"
                                      className={btn.cls}
                                      style={{ fontSize: '0.76rem', padding: '0.32rem 0.68rem' }}
                                      disabled={aiLabReviewSavingId === item.attempt_id}
                                      data-testid={`ai-lab-review-${btn.key}-${item.attempt_id}`}
                                      onClick={async () => {
                                        setAiLabReviewSavingId(item.attempt_id);
                                        setError('');
                                        try {
                                          const noteVal = aiLabReviewNotes[item.attempt_id] ?? item.trainer_note ?? '';
                                          const updated = await reviewInstructorAiLabAttempt(item.attempt_id, {
                                            status: btn.key,
                                            note: noteVal,
                                          });
                                          setAiLabEvidence((prev) => ({
                                            ...prev,
                                            items: (prev.items || []).map((row) =>
                                              row.attempt_id === item.attempt_id
                                                ? {
                                                    ...row,
                                                    trainer_review_status: updated.trainer_review_status,
                                                    trainer_note: updated.trainer_note,
                                                    trainer_reviewed_at: updated.trainer_reviewed_at,
                                                  }
                                                : row
                                            ),
                                          }));
                                          setToast(`Saved trainer review: ${btn.label}`);
                                          setTimeout(() => setToast(''), 3000);
                                        } catch (err) {
                                          setError(err.message || 'Failed to save trainer review');
                                        } finally {
                                          setAiLabReviewSavingId('');
                                        }
                                      }}
                                    >
                                      {aiLabReviewSavingId === item.attempt_id ? 'Saving...' : btn.label}
                                    </button>
                                  ))}
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : tab === 'queue' ? (
        <div>
          <div style={{ marginBottom: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <input
              id="inc-scored"
              type="checkbox"
              checked={includeScored}
              onChange={(e) => {
                const next = e.target.checked;
                setIncludeScored(next);
                loadAll(next);
              }}
            />
            <label htmlFor="inc-scored" style={{ fontSize: '0.875rem', color: 'var(--ww-ink-secondary)' }}>
              Include already-scored submissions for QA override
            </label>
          </div>
          <div className="ic-table-wrap">
            <table className="ic-table">
              <thead>
                <tr>
                  <th>Learner</th>
                  <th>Task & Stage</th>
                  <th>Status</th>
                  <th>Originality Signal</th>
                  <th>Score</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {queue.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ color: 'var(--ww-ink-muted)' }}>
                      No submissions waiting in the review queue.
                    </td>
                  </tr>
                ) : (
                  queue.map((item) => (
                    <tr key={item.submission_id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{item.learner_name}</div>
                        <div style={{ fontSize: '0.78rem', color: 'var(--ww-ink-muted)' }}>{item.learner_email}</div>
                      </td>
                      <td>
                        <div className="wl-meta-mono">{item.task_id}</div>
                        <div style={{ fontSize: '0.78rem', color: 'var(--ww-ink-muted)' }}>
                          {item.attempt_stage} #{item.attempt_number} · {item.word_count} words
                        </div>
                      </td>
                      <td>
                        <span className={`wl-badge ${item.review_status === 'unscored' ? 'wl-badge-warn' : 'wl-badge-ok'}`}>
                          {item.review_status}
                        </span>
                      </td>
                      <td>
                        <OriginalityBadge telemetry={item.originality_telemetry} />
                      </td>
                      <td className="wl-meta-mono">{item.overall_score != null ? `${item.overall_score}/10` : 'Unscored'}</td>
                      <td>
                        <button type="button" className="wl-btn wl-btn-secondary" onClick={() => openOverride(item)}>
                          <Sliders size={14} /> Review / Override
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div>
          <div style={{ marginBottom: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.65rem', flexWrap: 'wrap' }}>
            <label htmlFor="cal-task-filter" style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--ww-ink-secondary)' }}>
              Filter by task:
            </label>
            <select
              id="cal-task-filter"
              className="wl-input"
              style={{
                width: 'auto',
                minWidth: '180px',
                background: 'var(--ww-surface)',
                color: 'var(--ww-ink)',
                border: '1px solid var(--ww-border-strong)',
              }}
              value={calTaskFilter}
              onChange={(e) => handleCalFilterChange(e.target.value)}
            >
              <option value="">All tasks (PL1_A – PL7_B)</option>
              <option value="PL1_A">PL1_A · Status Update (Baseline)</option>
              <option value="PL1_B">PL1_B · Duplicate Carrier Feed (Transfer)</option>
              <option value="PL2">PL2 · Bug Handover Brief</option>
              <option value="PL3">PL3 · Production Incident Escalation</option>
              <option value="PL4">PL4 · Sprint Review Follow-up</option>
              <option value="PL5">PL5 · Ambiguous Spec Clarification</option>
              <option value="PL6">PL6 · Client Delay Notice</option>
              <option value="PL7_A">PL7_A · Payment Webhook Timeout (Baseline #2)</option>
              <option value="PL7_B">PL7_B · Auth Token Expiry Spike (Transfer #2)</option>
            </select>
          </div>
        <div className="wl-grid">
          {samples.map((s, idx) => (
            <div key={idx} className="wl-card">
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.6rem' }}>
                  <span className="wl-badge wl-badge-hints">{s.band}</span>
                  <span className="wl-meta-mono">{s.task_id} · {s.rubric_version}</span>
                </div>
                <h3 className="wl-card-title" style={{ fontSize: '1.05rem', marginBottom: '0.5rem' }}>
                  <BookOpen size={15} style={{ display: 'inline', marginRight: '0.4rem' }} />
                  {s.task_title}
                </h3>
                <blockquote className="wl-quote" style={{ fontStyle: 'normal', fontSize: '0.88rem' }}>
                  {s.sample_text}
                </blockquote>
                <p style={{ fontSize: '0.84rem', color: 'var(--ww-ink-secondary)', marginTop: '0.6rem', lineHeight: 1.55 }}>
                  <strong>Rater rationale:</strong> {s.rater_notes}
                </p>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', paddingTop: '0.65rem', borderTop: '1px solid var(--ww-border)' }}>
                {DIMS.map((d) => (
                  <span key={d} className="wl-badge wl-badge-neutral wl-mono">
                    {DIM_LABELS[d] || d}: {s.rubric_scores?.[d]}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
        </div>
      )}

      {/* Bulk Roster Import Modal */}
      {showReleaseModal && createPortal(
        <div
          className="ww-readiness-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="Confirm Transfer Release"
          onClick={(e) => { if (e.target === e.currentTarget) setShowReleaseModal(false); }}
        >
          <div className="ww-readiness-modal" style={{ maxWidth: 480 }}>
            <div className="ww-readiness-header" style={{ marginBottom: '0.85rem', paddingBottom: '0.75rem' }}>
              <div>
                <p className="ww-readiness-eyebrow">COHORT ASSESSMENT CONTROL</p>
                <h2 className="ww-readiness-title" style={{ fontSize: '1.15rem' }}>
                  {summary?.transfer_release?.release_all_transfers ? 'Lock Unseen Transfer Tasks?' : 'Release Unseen Transfer Tasks?'}
                </h2>
              </div>
            </div>
            <p style={{ fontSize: '0.86rem', color: 'var(--ww-ink-secondary)', lineHeight: 1.55, margin: '0 0 1.25rem' }}>
              {summary?.transfer_release?.release_all_transfers
                ? 'Locking transfer tasks (PL1_B, PL7_B) will hide them from learners who have not opened them yet.'
                : 'Releasing transfer tasks (PL1_B, PL7_B) immediately unlocks the unseen post-training assessments for every learner in this cohort. Make sure baseline and practice loops are complete first.'}
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem' }}>
              <button type="button" className="wl-btn wl-btn-secondary" onClick={() => setShowReleaseModal(false)}>
                Cancel
              </button>
              <button
                type="button"
                className="wl-btn wl-btn-primary"
                disabled={releasingTransfer}
                onClick={async () => {
                  setShowReleaseModal(false);
                  await handleToggleTransferRelease();
                }}
              >
                {summary?.transfer_release?.release_all_transfers ? 'Confirm Lock' : 'Confirm Release'}
              </button>
            </div>
          </div>
        </div>,
        document.body
      )}

      {showImportModal && createPortal(
        <div className="wl-modal-backdrop" onClick={() => { setShowImportModal(false); if (importResult) { setImportCsvText(''); setImportResult(null); } }}>
          <div className="wl-modal" role="dialog" aria-modal="true" aria-label="Bulk Roster Import" onClick={(e) => e.stopPropagation()}>
            <div className="wl-modal-header">
              <h2 style={{ fontFamily: 'var(--ww-font-display)', fontSize: '1.3rem', fontWeight: 600, margin: 0 }}>
                Bulk Roster Import
              </h2>
              <button type="button" className="wl-btn wl-btn-secondary" onClick={() => { setShowImportModal(false); if (importResult) { setImportCsvText(''); setImportResult(null); } }}>
                Close
              </button>
            </div>
            <form onSubmit={handleImportRoster} className="wl-modal-form">
              <div className="wl-modal-body">
                <p style={{ fontSize: '0.86rem', color: 'var(--ww-ink-secondary)', marginBottom: '0.75rem' }}>
                  Paste learners as <code>Name,Email</code> (one per line). Existing emails are safely skipped and cohort seat caps are enforced automatically.
                </p>
                <textarea
                  className="wl-input"
                  rows={7}
                  placeholder={"Aarav Sharma,aarav@college.edu\nDiya Nair,diya@college.edu"}
                  value={importCsvText}
                  onChange={(e) => { setImportCsvText(e.target.value); if (importResult) setImportResult(null); }}
                  style={{ width: '100%', fontFamily: 'var(--ww-font-mono)', fontSize: '0.84rem', marginBottom: '0.75rem', background: 'var(--ww-ground)', color: 'var(--ww-ink)', border: '1px solid var(--ww-border-strong)' }}
                />
                {importResult && (
                  <div className="wl-banner wl-banner-info" style={{ marginBottom: '0.25rem' }}>
                    <span>
                      Imported: <strong>{importResult.imported_count}</strong> · Welcome emails sent: <strong>{importResult.emails_sent ?? 0}</strong> · Skipped: <strong>{importResult.skipped_count}</strong> · Seats used: <strong>{importResult.seats_used}/{importResult.seat_limit}</strong>
                    </span>
                  </div>
                )}
              </div>
              <div className="wl-modal-footer">
                <button
                  type="button"
                  className="wl-btn wl-btn-secondary"
                  onClick={() => {
                    setShowImportModal(false);
                    if (importResult) {
                      setImportCsvText('');
                      setImportResult(null);
                    }
                  }}
                >
                  {importResult ? 'Done' : 'Cancel'}
                </button>
                {!importResult && (
                  <button type="submit" className="wl-btn wl-btn-primary" disabled={importing || !importCsvText.trim()}>
                    <Upload size={14} /> {importing ? 'Importing...' : 'Import Learners'}
                  </button>
                )}
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}

      {/* Instructor Override Modal */}
      {selected && createPortal(
        <div className="wl-modal-backdrop" onClick={() => setSelected(null)}>
          <div className="wl-modal" role="dialog" aria-modal="true" aria-label="Instructor Review and Override" onClick={(e) => e.stopPropagation()}>
            <div className="wl-modal-header">
              <h2 style={{ fontFamily: 'var(--ww-font-display)', fontSize: '1.25rem', fontWeight: 600, margin: 0 }}>
                Instructor Review & Override — {selected.learner_name}
              </h2>
              <span className="wl-meta-mono">{selected.task_id}</span>
            </div>
            <div className="wl-modal-body">

            <div className="wl-prompt-box" style={{ marginBottom: '0.85rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.25rem' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--ww-ink-muted)' }}>
                  Learner Submission ({selected.word_count} words)
                </span>
                <OriginalityBadge telemetry={selected.originality_telemetry} />
              </div>
              {selected.originality_telemetry && (selected.originality_telemetry.paste_count > 0 || selected.originality_telemetry.tab_blur_count > 0) && (
                <div className="wl-meta-mono" style={{ fontSize: '0.74rem', marginBottom: '0.4rem' }}>
                  {selected.originality_telemetry.paste_count} paste(s) · {selected.originality_telemetry.tab_blur_count} tab switch(es)
                </div>
              )}
              <p style={{ fontSize: '0.92rem', lineHeight: 1.65, whiteSpace: 'pre-wrap' }}>
                {selected.submitted_text}
              </p>
            </div>

            {selected.evaluation_error && (
              <div className="wl-banner wl-banner-warn" style={{ marginBottom: '0.85rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
                  <AlertTriangle size={14} style={{ flexShrink: 0 }} />
                  <span>
                    {selected.evaluation_error === 'no_allowed_provider_configured'
                      ? 'Pending manual review — automated scoring is currently paused.'
                      : `Evaluation note: ${String(selected.evaluation_error).replace(/_/g, ' ')}`}
                  </span>
                </div>
              </div>
            )}

            <form onSubmit={handleSaveOverride} style={{ display: 'grid', gap: '0.85rem' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: '0.6rem' }}>
                {DIMS.map((d) => (
                  <label key={d} style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', fontWeight: 600 }}>
                    {DIM_LABELS[d] || d}
                    <input
                      type="number"
                      step="0.1"
                      min="0"
                      max="10"
                      value={overrideDims[d]}
                      onChange={(e) => {
                        const nextDims = { ...overrideDims, [d]: e.target.value };
                        setOverrideDims(nextDims);
                        const mean = computeRubricMean(nextDims);
                        if (mean !== '') setOverrideOverall(mean);
                      }}
                      style={{ padding: '0.45rem', border: '1px solid var(--ww-border-strong)', borderRadius: '5px' }}
                    />
                  </label>
                ))}
                <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', fontWeight: 700, color: 'var(--ww-accent)' }}>
                  Overall (0–10)
                  <input
                    type="number"
                    step="0.1"
                    min="0"
                    max="10"
                    required
                    value={overrideOverall}
                    onChange={(e) => setOverrideOverall(e.target.value)}
                    style={{ padding: '0.45rem', border: '1px solid var(--ww-accent)', borderRadius: '5px' }}
                  />
                </label>
              </div>

              {overallDelta > 0.5 && (
                <div className="wl-banner wl-banner-warn" style={{ fontSize: '0.82rem', padding: '0.45rem 0.7rem' }}>
                  <AlertTriangle size={14} style={{ display: 'inline', marginRight: '0.35rem' }} />
                  Manual overall ({overrideOverall}) differs from the 5-dimension mean ({computedOverallMean}) by {overallDelta.toFixed(1)} points.
                </div>
              )}

              <label style={{ display: 'grid', gap: '0.3rem', fontSize: '0.85rem', fontWeight: 600 }}>
                Override reason (required for audit trail)
                <input
                  type="text"
                  required
                  minLength={5}
                  placeholder="e.g., Manual marking after LLM timeout; verified factual accuracy and owner."
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  style={{ padding: '0.55rem 0.7rem', border: '1px solid var(--ww-border-strong)', borderRadius: '5px' }}
                />
              </label>

              <label style={{ display: 'grid', gap: '0.3rem', fontSize: '0.85rem', fontWeight: 600 }}>
                Feedback note for learner (optional)
                <textarea
                  rows={3}
                  value={overrideComment}
                  onChange={(e) => setOverrideComment(e.target.value)}
                  style={{ padding: '0.55rem 0.7rem', border: '1px solid var(--ww-border-strong)', borderRadius: '5px' }}
                />
              </label>

              <div className="wl-modal-footer-inline">
                <button type="button" className="wl-btn wl-btn-secondary" onClick={() => setSelected(null)}>
                  Cancel
                </button>
                <button type="submit" className="wl-btn wl-btn-primary" disabled={saving}>
                  {saving ? 'Saving...' : 'Save override'}
                </button>
              </div>
            </form>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
