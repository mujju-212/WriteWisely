import React, { useState, useEffect } from 'react';
import { fetchPracticeTemplates, fetchPracticeHistory } from '../services/api';

const FILTERS = [
  'all', 'email', 'letter', 'essay', 'report',
  'journal', 'conversation', 'message', 'article',
  'story', 'description', 'cover_letter', 'meeting_notes',
];

const FILTER_LABEL = (f) => {
  const names = {
    email: 'Email', letter: 'Letter', essay: 'Essay', report: 'Report',
    journal: 'Journal', conversation: 'Conversation', message: 'Message',
    article: 'Article', story: 'Story', description: 'Description',
    cover_letter: 'Cover Letter', meeting_notes: 'Meeting Notes',
    all: 'All',
  };
  return names[f] || f;
};

const formatTypeLabel = (raw) => {
  if (!raw) return 'Writing';
  return String(raw)
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
};

const LEVEL_LABELS = {
  beginner: 'Beginner',
  intermediate: 'Intermediate',
  advanced: 'Advanced',
};

export default function PracticeHome({ onNavigate }) {
  const [templates, setTemplates] = useState([]);
  const [history, setHistory] = useState([]);
  const [stats, setStats] = useState({ total_done: 0, avg_score: 0 });
  const [userLevel, setUserLevel] = useState('beginner');
  const [filter, setFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const [histLoading, setHistLoading] = useState(true);

  useEffect(() => {
    fetchPracticeTemplates()
      .then(d => {
        setTemplates(d.templates || []);
        setUserLevel(d.user_level || 'beginner');
      })
      .catch(console.error)
      .finally(() => setLoading(false));

    fetchPracticeHistory()
      .then(d => {
        setHistory(d.history || []);
        setStats(d.stats || { total_done: 0, avg_score: 0 });
      })
      .catch(console.error)
      .finally(() => setHistLoading(false));
  }, []);

  const filtered = filter === 'all'
    ? templates
    : templates.filter(t => {
        if (filter === 'email') return t.type === 'email' || t.type?.startsWith('email');
        if (filter === 'essay') return t.type === 'essay' || t.type?.startsWith('essay');
        return t.type === filter;
      });

  const handleRandom = () => {
    const available = filtered.filter(t => !t.locked);
    if (!available.length) return;
    const pick = available[Math.floor(Math.random() * available.length)];
    onNavigate('editor', pick.task_id);
  };

  return (
    <div className="pw-root" style={{ maxWidth: 1280, width: '100%', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      {/* Minimal Modern Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: '1rem', paddingBottom: '0.75rem', borderBottom: '1px solid var(--ww-border)' }}>
        <div>
          <h1 style={{ fontSize: '1.5rem', fontWeight: 700, letterSpacing: '-0.025em', color: 'var(--ww-ink)', margin: 0 }}>
            Practice Panel
          </h1>
          <p style={{ color: 'var(--ww-ink-muted)', margin: '4px 0 0', fontSize: '0.86rem' }}>
            Focused writing prompts across workplace and general formats.
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: '1rem', padding: '7px 14px', borderRadius: 8, background: 'var(--ww-surface)', border: '1px solid var(--ww-border)', fontSize: '0.78rem', color: 'var(--ww-ink-muted)' }}>
            <span>Level <strong style={{ color: 'var(--ww-ink)', fontWeight: 600 }}>{LEVEL_LABELS[userLevel] || 'Beginner'}</strong></span>
            <span style={{ opacity: 0.35 }}>|</span>
            <span>Done <strong style={{ color: 'var(--ww-ink)', fontWeight: 600 }}>{histLoading ? '—' : stats.total_done}</strong></span>
            <span style={{ opacity: 0.35 }}>|</span>
            <span>Avg <strong style={{ color: 'var(--ww-ink)', fontWeight: 600 }}>{histLoading ? '—' : `${stats.avg_score}/10`}</strong></span>
          </div>
          <button
            type="button"
            onClick={handleRandom}
            style={{
              background: 'var(--ww-ink)',
              color: 'var(--ww-ground)',
              border: '1px solid var(--ww-ink)',
              borderRadius: 7,
              padding: '7px 14px',
              fontWeight: 600,
              fontSize: '0.8rem',
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              fontFamily: 'inherit',
            }}
          >
            <i className="fa-solid fa-shuffle" style={{ fontSize: '0.74rem' }}></i>
            Random task
          </button>
        </div>
      </div>

      {/* Compact Filter Strip */}
      <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', alignItems: 'center' }}>
        {FILTERS.map(f => {
          const active = filter === f;
          return (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              style={{
                padding: '5px 12px',
                borderRadius: 6,
                fontSize: '0.78rem',
                fontWeight: active ? 600 : 500,
                cursor: 'pointer',
                fontFamily: 'inherit',
                border: active ? '1px solid var(--ww-ink)' : '1px solid var(--ww-border)',
                background: active ? 'var(--ww-ink)' : 'var(--ww-surface)',
                color: active ? 'var(--ww-ground)' : 'var(--ww-ink-muted)',
                transition: 'border-color 0.12s ease, color 0.12s ease',
              }}
            >
              {FILTER_LABEL(f)}
            </button>
          );
        })}
      </div>

      {/* Calm Monochrome Task Cards */}
      {loading ? (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))', gap: '0.875rem' }}>
          {[1, 2, 3, 4, 5, 6].map(i => (
            <div key={i} style={{ height: 176, borderRadius: 10, background: 'var(--ww-surface)', border: '1px solid var(--ww-border)' }} />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '3rem', color: 'var(--ww-ink-muted)', background: 'var(--ww-surface)', borderRadius: 10, border: '1px solid var(--ww-border)' }}>
          <p style={{ margin: 0, fontWeight: 500, fontSize: '0.9rem' }}>No tasks match this filter.</p>
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))', gap: '0.875rem' }}>
          {filtered.map(task => (
            <TaskCard
              key={task.task_id}
              task={task}
              onStart={() => !task.locked && onNavigate('editor', task.task_id)}
            />
          ))}
        </div>
      )}

      {/* Recent Practice */}
      <div style={{ background: 'var(--ww-surface)', borderRadius: 10, border: '1px solid var(--ww-border)', padding: '1.15rem 1.25rem' }}>
        <h2 style={{ margin: '0 0 0.75rem', fontSize: '0.92rem', fontWeight: 600, color: 'var(--ww-ink)' }}>
          Recent Practice
        </h2>
        {histLoading ? (
          <p style={{ color: 'var(--ww-ink-muted)', fontSize: '0.82rem', margin: 0 }}>Loading history...</p>
        ) : history.length === 0 ? (
          <p style={{ color: 'var(--ww-ink-muted)', fontSize: '0.84rem', margin: 0 }}>
            No completed tasks yet. Pick any prompt above to start.
          </p>
        ) : (
          history.map((item, i) => (
            <div key={i} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '9px 0', borderTop: i > 0 ? '1px solid var(--ww-border)' : 'none' }}>
              <div>
                <p style={{ margin: 0, fontWeight: 600, color: 'var(--ww-ink)', fontSize: '0.85rem' }}>
                  {item.task_title}
                </p>
                <p style={{ margin: '2px 0 0', color: 'var(--ww-ink-muted)', fontSize: '0.75rem' }}>
                  {formatTypeLabel(item.task_type)} · {item.submitted_at ? new Date(item.submitted_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : ''}
                </p>
              </div>
              <div style={{ textAlign: 'right', fontFamily: 'var(--ww-font-mono)' }}>
                <span style={{ fontWeight: 600, color: 'var(--ww-ink)', fontSize: '0.85rem' }}>{item.overall_score != null ? `${item.overall_score}/10` : 'Unscored'}</span>
                <span style={{ display: 'block', fontSize: '0.72rem', color: 'var(--ww-ink-muted)' }}>+{item.credits_earned} pts</span>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

function TaskCard({ task, onStart }) {
  const lvlLabel = LEVEL_LABELS[task.level] || 'Beginner';

  return (
    <div
      onClick={onStart}
      style={{
        background: 'var(--ww-surface)',
        border: '1px solid var(--ww-border)',
        borderRadius: 10,
        padding: '1.1rem 1.15rem',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        gap: '0.75rem',
        cursor: task.locked ? 'not-allowed' : 'pointer',
        opacity: task.locked ? 0.55 : 1,
        transition: 'border-color 0.14s ease',
      }}
      onMouseEnter={(e) => { if (!task.locked) e.currentTarget.style.borderColor = 'var(--ww-border-strong)'; }}
      onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--ww-border)'; }}
    >
      <div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 8 }}>
          <span style={{ fontSize: '0.72rem', fontWeight: 500, color: 'var(--ww-ink-muted)' }}>
            {formatTypeLabel(task.type)}
          </span>
          <span style={{
            fontSize: '0.7rem',
            fontWeight: 500,
            color: 'var(--ww-ink-secondary)',
            background: 'var(--ww-surface-subtle)',
            border: '1px solid var(--ww-border)',
            borderRadius: 5,
            padding: '2px 7px',
          }}>
            {lvlLabel}
          </span>
        </div>

        <h3 style={{ margin: '0 0 6px', fontWeight: 600, color: 'var(--ww-ink)', fontSize: '0.92rem', lineHeight: 1.35 }}>
          {task.title}
        </h3>

        <p style={{
          margin: 0,
          color: 'var(--ww-ink-muted)',
          fontSize: '0.8rem',
          lineHeight: 1.5,
          display: '-webkit-box',
          WebkitLineClamp: 3,
          WebkitBoxOrient: 'vertical',
          overflow: 'hidden',
        }}>
          {task.description}
        </p>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingTop: 10, borderTop: '1px solid var(--ww-border)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.75rem', color: 'var(--ww-ink-muted)', fontFamily: 'var(--ww-font-mono)' }}>
          {Number(task.credits ?? task.points ?? 0) > 0 && <span>{task.credits ?? task.points} pts</span>}
          {task.last_score !== null && task.last_score !== undefined && (
            <span>· {task.last_score}/10</span>
          )}
        </div>
        {task.locked ? (
          <span style={{ fontSize: '0.74rem', color: 'var(--ww-ink-muted)' }}>
            <i className="fa-solid fa-lock" style={{ marginRight: 5 }}></i>Locked
          </span>
        ) : (
          <button
            type="button"
            style={{
              padding: '5px 12px',
              borderRadius: 6,
              background: 'var(--ww-surface-subtle)',
              color: 'var(--ww-ink)',
              border: '1px solid var(--ww-border)',
              fontWeight: 600,
              fontSize: '0.76rem',
              cursor: 'pointer',
              fontFamily: 'inherit',
            }}
          >
            Start
          </button>
        )}
      </div>
    </div>
  );
}
