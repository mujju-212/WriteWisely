import React, { useState, useEffect } from 'react';
import {
  BookOpen, Lock, CheckCircle2, Play, ChevronRight,
  Loader2, AlertCircle, Compass, Layers, Award, Star
} from 'lucide-react';
import { getAllLevels } from '../services/dataService';

const ALL_LEVELS = [
  { level: 1, title: 'Basic Spelling Rules', category: 'beginner' },
  { level: 2, title: 'Punctuation Basics', category: 'beginner' },
  { level: 3, title: 'Common Grammar Mistakes', category: 'beginner' },
  { level: 4, title: 'Sentence Structure', category: 'beginner' },
  { level: 5, title: 'Formal vs Informal Writing', category: 'beginner' },
  { level: 6, title: 'Capitalization Rules', category: 'beginner' },
  { level: 7, title: 'Apostrophes & Contractions', category: 'beginner' },
  { level: 8, title: 'Articles (a, an, the)', category: 'beginner' },
  { level: 9, title: 'Basic Tenses & Time Signals', category: 'beginner' },
  { level: 10, title: 'Beginner Assessment & Homophones', category: 'beginner' },
  { level: 11, title: 'Semicolons, Colons & Quotation Marks', category: 'intermediate' },
  { level: 12, title: 'Modifiers & Sentence Clarity', category: 'intermediate' },
  { level: 13, title: 'Active vs Passive Voice', category: 'intermediate' },
  { level: 14, title: 'Commonly Confused Words', category: 'intermediate' },
  { level: 15, title: 'Paragraph Structure & Topic Sentences', category: 'intermediate' },
  { level: 16, title: 'Transition Words & Cohesion', category: 'intermediate' },
  { level: 17, title: 'Perfect & Progressive Tenses', category: 'intermediate' },
  { level: 18, title: 'Prepositions & Indianisms', category: 'intermediate' },
  { level: 19, title: 'Professional Tone & Global English', category: 'intermediate' },
  { level: 20, title: 'Intermediate Assessment', category: 'intermediate' },
  { level: 21, title: 'Style, Tone & Diplomatic Language', category: 'advanced' },
  { level: 22, title: 'Conciseness & Plain English', category: 'advanced' },
  { level: 23, title: 'Em Dashes, En Dashes & Hyphens', category: 'advanced' },
  { level: 24, title: 'Parallel Structure', category: 'advanced' },
  { level: 25, title: 'Conditional Sentences & Nuance', category: 'advanced' },
  { level: 26, title: 'Academic & Analytical Writing', category: 'advanced' },
  { level: 27, title: 'Business & Executive Writing', category: 'advanced' },
  { level: 28, title: 'Persuasive & Storytelling Techniques', category: 'advanced' },
  { level: 29, title: 'Editing & Proofreading Mastery', category: 'advanced' },
  { level: 30, title: 'Final Assessment & Mastery Capstone', category: 'advanced' },
];

const CAT_CONFIG = {
  beginner:     { Icon: Compass, label: 'Beginner',     range: 'Levels 1–10' },
  intermediate: { Icon: Layers,  label: 'Intermediate', range: 'Levels 11–20' },
  advanced:     { Icon: Award,   label: 'Advanced',     range: 'Levels 21–30' },
};

function LevelCard({ level, title, status, quizScore, quizTotal, creditsEarned, onClick }) {
  const isComingSoon = status === 'coming_soon';
  const isLocked = status === 'locked' || isComingSoon;
  const isCompleted = status === 'completed';
  const isInProgress = status === 'in_progress';
  const isAvailable = status === 'available';

  return (
    <div
      onClick={isLocked ? undefined : onClick}
      style={{
        background: 'var(--ww-surface)',
        borderRadius: 10,
        padding: '1rem 1.05rem',
        cursor: isLocked ? 'default' : 'pointer',
        opacity: isLocked ? 0.52 : 1,
        border: isInProgress
          ? '1px solid var(--ww-ink)'
          : '1px solid var(--ww-border)',
        transition: 'border-color 0.14s ease',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        minHeight: 112,
      }}
      onMouseEnter={(e) => { if (!isLocked && !isInProgress) e.currentTarget.style.borderColor = 'var(--ww-border-strong)'; }}
      onMouseLeave={(e) => { if (!isLocked && !isInProgress) e.currentTarget.style.borderColor = 'var(--ww-border)'; }}
    >
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
          <span
            style={{
              fontFamily: 'var(--ww-font-mono)',
              fontSize: '0.72rem',
              fontWeight: 600,
              padding: '2px 7px',
              borderRadius: 5,
              background: isInProgress ? 'var(--ww-ink)' : 'var(--ww-surface-subtle)',
              color: isInProgress ? 'var(--ww-ground)' : 'var(--ww-ink-muted)',
              border: isInProgress ? '1px solid var(--ww-ink)' : '1px solid var(--ww-border)',
            }}
          >
            {String(level).padStart(2, '0')}
          </span>

          {isCompleted && <CheckCircle2 size={15} strokeWidth={1.75} style={{ color: 'var(--ww-ok)', flexShrink: 0 }} />}
          {isInProgress && <BookOpen size={15} strokeWidth={1.75} style={{ color: 'var(--ww-ink)', flexShrink: 0 }} />}
          {isAvailable && <Play size={14} strokeWidth={1.75} style={{ color: 'var(--ww-ink-muted)', flexShrink: 0 }} />}
          {isLocked && <Lock size={14} strokeWidth={1.75} style={{ color: 'var(--ww-ink-muted)', opacity: 0.65, flexShrink: 0 }} />}
        </div>

        <p style={{ fontSize: '0.84rem', fontWeight: 600, color: 'var(--ww-ink)', margin: '0 0 8px', lineHeight: 1.35 }}>
          {title}
        </p>
      </div>

      <div>
        {isCompleted && (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '0.72rem', color: 'var(--ww-ink-muted)', fontFamily: 'var(--ww-font-mono)' }}>
            {quizScore !== undefined && <span style={{ color: 'var(--ww-ok)', fontWeight: 600 }}>{quizScore}/{quizTotal}</span>}
            {creditsEarned > 0 && (
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                <Star size={11} strokeWidth={1.75} /> {creditsEarned} cr
              </span>
            )}
          </div>
        )}
        {isInProgress && (
          <span style={{ fontSize: '0.75rem', color: 'var(--ww-ink)', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
            Continue <ChevronRight size={13} strokeWidth={1.75} />
          </span>
        )}
        {isAvailable && (
          <span style={{ fontSize: '0.75rem', color: 'var(--ww-ink-muted)', fontWeight: 500, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
            Start <ChevronRight size={13} strokeWidth={1.75} />
          </span>
        )}
        {isLocked && (
          <span style={{ fontSize: '0.72rem', color: 'var(--ww-ink-muted)', fontWeight: 500 }}>
            {isComingSoon ? 'Coming soon' : 'Locked'}
          </span>
        )}
      </div>
    </div>
  );
}

export default function LearningHome({ onNavigateToLesson }) {
  const [levels, setLevels] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    getAllLevels()
      .then((res) => {
        if (cancelled) return;
        const apiLevels = res?.levels || res || [];
        const apiMap = {};
        apiLevels.forEach((l) => { apiMap[l.level_id || l.level] = l; });
        const merged = ALL_LEVELS.map((def) => {
          const api = apiMap[def.level];
          if (!api) {
            const status = def.level <= 30 ? 'available' : 'coming_soon';
            return { ...def, status, available: status === 'available', has_content: def.level <= 30 };
          }
          const hasContent = Boolean(api.has_content);
          const status = hasContent ? (api.status || (def.level <= 1 ? 'available' : 'locked')) : 'coming_soon';
          return {
            ...def,
            ...api,
            has_content: hasContent,
            status,
            available: ['available', 'in_progress', 'completed'].includes(status),
          };
        });
        setLevels(merged);
      })
      .catch(() => {
        const fallback = ALL_LEVELS.map((d) => ({ ...d, status: d.level <= 30 ? 'available' : 'coming_soon', available: d.level <= 30, has_content: d.level <= 30 }));
        if (!cancelled) { setLevels(fallback); setError('Could not load progress from server'); }
      })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  const completedCount = levels.filter((l) => l.status === 'completed').length;
  const progressPct = levels.length > 0 ? Math.round((completedCount / 30) * 100) : 0;

  const sections = [
    { key: 'beginner', levels: levels.filter((l) => l.category === 'beginner') },
    { key: 'intermediate', levels: levels.filter((l) => l.category === 'intermediate') },
    { key: 'advanced', levels: levels.filter((l) => l.category === 'advanced') },
  ];

  return (
    <div style={{ maxWidth: 1280, width: '100%', margin: '0 auto', padding: '0 0 2.5rem', display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      {/* Clean Minimal Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: '1rem', paddingBottom: '0.75rem', borderBottom: '1px solid var(--ww-border)' }}>
        <div>
          <h1 style={{ fontSize: '1.5rem', fontWeight: 700, letterSpacing: '-0.025em', color: 'var(--ww-ink)', margin: 0 }}>
            Learning Path
          </h1>
          <p style={{ color: 'var(--ww-ink-muted)', fontSize: '0.86rem', margin: '4px 0 0' }}>
            30 structured levels covering grammar, clarity, and workplace writing.
          </p>
        </div>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.85rem', padding: '7px 14px', borderRadius: 8, background: 'var(--ww-surface)', border: '1px solid var(--ww-border)', fontSize: '0.78rem', color: 'var(--ww-ink-muted)' }}>
          <span>Completed <strong style={{ color: 'var(--ww-ink)', fontWeight: 600, fontFamily: 'var(--ww-font-mono)' }}>{completedCount}/30</strong></span>
          <span style={{ opacity: 0.35 }}>|</span>
          <span style={{ fontFamily: 'var(--ww-font-mono)', fontWeight: 600, color: 'var(--ww-ink)' }}>{progressPct}%</span>
        </div>
      </div>

      {/* Slim Progress Strip */}
      <div style={{ background: 'var(--ww-surface)', borderRadius: 10, padding: '0.9rem 1.15rem', border: '1px solid var(--ww-border)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--ww-ink)' }}>Overall Progress</span>
          <span style={{ fontSize: '0.76rem', fontWeight: 600, fontFamily: 'var(--ww-font-mono)', color: 'var(--ww-ink-muted)' }}>{completedCount} of 30 levels</span>
        </div>
        <div style={{ height: 5, background: 'var(--ww-surface-subtle)', borderRadius: 999, overflow: 'hidden' }}>
          <div style={{ height: '100%', width: `${Math.max(progressPct, 0)}%`, background: 'var(--ww-ink)', borderRadius: 999, transition: 'width 0.4s ease' }} />
        </div>
        {error && (
          <p style={{ fontSize: '0.75rem', color: 'var(--ww-warn)', marginTop: 8, marginBottom: 0, display: 'flex', alignItems: 'center', gap: 5 }}>
            <AlertCircle size={13} strokeWidth={1.75} /> {error}
          </p>
        )}
      </div>

      {loading ? (
        <div style={{ textAlign: 'center', padding: '3rem', color: 'var(--ww-ink-muted)' }}>
          <Loader2 size={24} strokeWidth={1.75} style={{ margin: '0 auto 10px', animation: 'spin 0.8s linear infinite' }} />
          <p style={{ margin: 0, fontSize: '0.85rem' }}>Loading learning path...</p>
          <style>{`@keyframes spin{to{transform:rotate(360deg)}}`}</style>
        </div>
      ) : (
        sections.map(({ key, levels: sLevels }) => {
          const { Icon, label, range } = CAT_CONFIG[key];
          const doneInSec = sLevels.filter((l) => l.status === 'completed').length;
          return (
            <div key={key} style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <span style={{ width: 26, height: 26, borderRadius: 6, background: 'var(--ww-surface-subtle)', border: '1px solid var(--ww-border)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', color: 'var(--ww-ink-muted)' }}>
                  <Icon size={14} strokeWidth={1.75} />
                </span>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
                  <h2 style={{ fontSize: '0.96rem', fontWeight: 600, color: 'var(--ww-ink)', margin: 0 }}>{label}</h2>
                  <span style={{ fontSize: '0.75rem', color: 'var(--ww-ink-muted)' }}>{range}</span>
                </div>
                <div style={{ flex: 1, height: 1, background: 'var(--ww-border)', marginLeft: 4 }} />
                <span style={{ fontFamily: 'var(--ww-font-mono)', fontSize: '0.72rem', fontWeight: 500, color: 'var(--ww-ink-muted)', background: 'var(--ww-surface)', border: '1px solid var(--ww-border)', padding: '2px 8px', borderRadius: 6 }}>
                  {doneInSec}/{sLevels.length}
                </span>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: '0.75rem' }}>
                {sLevels.map((l) => (
                  <LevelCard
                    key={l.level}
                    level={l.level}
                    title={l.title}
                    status={l.status}
                    quizScore={l.quiz_score}
                    quizTotal={l.quiz_total}
                    creditsEarned={l.credits_earned}
                    onClick={() => onNavigateToLesson?.(l.level)}
                  />
                ))}
              </div>
            </div>
          );
        })
      )}
    </div>
  );
}
