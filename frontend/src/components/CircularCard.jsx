import { useState } from 'react'
import { LABELS, LANGUAGES } from '../i18n/labels.js'
import { computeDaysLeft, downloadDeadlineIcs } from '../utils/ics.js'
import AudioPlayer from './AudioPlayer.jsx'

function CitationButton({ sourceIds = [], onOpenReceipt, title = 'Tap to see original sentence' }) {
  if (!sourceIds.length) return null
  return (
    <button
      type="button"
      className="cite-btn"
      onClick={() => onOpenReceipt?.(sourceIds[0])}
      title={title}
    >
      [{sourceIds.join(', ')}]
    </button>
  )
}

export default function CircularCard({
  card,
  reviewStatus = 'unreviewed',
  fromCache = false,
  twoKeyNotes = [],
  onOpenReceipt,
  onSwitchLanguage,
  switchingLanguage = false,
}) {
  const [checkedDocs, setCheckedDocs] = useState({})
  const lang = card?.language || 'en'
  const t = LABELS[lang] || LABELS.en

  const verifiedDeadline = card?.deadline?.status === 'verified' ? card.deadline.value : ''
  const daysLeft = verifiedDeadline ? computeDaysLeft(verifiedDeadline) : null
  const docs = card?.documents || []
  const hasUnverifiedCriticalFact = Boolean(card?.deadline?.value && !verifiedDeadline) ||
    (card?.money || []).some((item) => item.status !== 'verified')
  const doneCount = docs.filter((_, idx) => Boolean(checkedDocs[idx])).length

  const toggleDoc = (idx) => {
    setCheckedDocs((prev) => ({ ...prev, [idx]: !prev[idx] }))
  }

  return (
    <article className="nutrition-card" aria-label="Simplified Circular Card">
      {/* 1. Title & Issuing Body */}
      <div className="nc-section nc-header">
        <div className="card-header-row">
          <span className="nc-kicker">1. {t.sections.titleBody}</span>
          <div className="row-actions">
            {fromCache && <span className="status-pill status-warn">{t.demoCacheBadge}</span>}
            {(lang !== 'en' || reviewStatus === 'unreviewed') && (
              <span className="status-pill status-warn">{t.unreviewedBadge}</span>
            )}
          </div>
        </div>
        <h2 className="nc-title">{card.title || t.untitledCircular}</h2>
        <div className="nc-issuer">{card.issuing_body || t.issuingBodyNotStated}</div>
      </div>

      {/* 2. Deadline */}
      <div className="nc-section nc-deadline">
        <div className="nc-label">
          <span>2. {t.sections.deadline}</span>
          <CitationButton sourceIds={card.deadline?.source_ids} onOpenReceipt={onOpenReceipt} />
        </div>
        {card.deadline?.value ? (
          <div className="row-actions">
            {verifiedDeadline && <span className="nc-deadline-value">{verifiedDeadline}</span>}
            {daysLeft !== null && (
              <span className={`status-pill ${daysLeft < 0 ? 'status-err' : 'status-ok'}`}>
                {t.daysLeft(daysLeft)}
              </span>
            )}
            {card.deadline.status === 'check' && (
              <span className="status-pill status-warn">{t.verifyBadge}</span>
            )}
          </div>
        ) : (
          <div className="muted">
            {t.noDeadline}
            {card.deadline?.status === 'check' && (
              <span className="status-pill status-warn" style={{ marginLeft: 8 }}>
                {t.verifyBadge}
              </span>
            )}
          </div>
        )}
      </div>

      {/* 3. Who this applies to */}
      <div className="nc-section">
        <div className="nc-label">3. {t.sections.appliesTo}</div>
        {card.applies_to?.length ? (
          <ul className="nc-list">
            {card.applies_to.map((item, idx) => (
              <li key={idx}>
                <span>{item.text}</span>{' '}
                <CitationButton sourceIds={item.source_ids} onOpenReceipt={onOpenReceipt} />
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t.noneListed}</p>
        )}
      </div>

      {/* 4. Documents needed (checklist) */}
      <div className="nc-section">
        <div className="nc-label">
          <span>4. {t.sections.documents}</span>
          {docs.length > 0 && (
            <span className="muted">{t.checklistProgress(doneCount, docs.length)}</span>
          )}
        </div>
        {docs.length ? (
          <ul className="nc-checklist">
            {docs.map((item, idx) => (
              <li key={idx} className={checkedDocs[idx] ? 'doc-done' : ''}>
                <label className="doc-check-label">
                  <input
                    type="checkbox"
                    checked={Boolean(checkedDocs[idx])}
                    onChange={() => toggleDoc(idx)}
                  />
                  <span>{item.text}</span>
                </label>
                <CitationButton sourceIds={item.source_ids} onOpenReceipt={onOpenReceipt} />
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t.noneListed}</p>
        )}
      </div>

      {/* 5. Steps (numbered, max 6) */}
      <div className="nc-section">
        <div className="nc-label">5. {t.sections.steps}</div>
        {card.steps?.length ? (
          <ol className="nc-steps">
            {card.steps.slice(0, 6).map((item, idx) => (
              <li key={idx}>
                <span>{item.text}</span>{' '}
                <CitationButton sourceIds={item.source_ids} onOpenReceipt={onOpenReceipt} />
              </li>
            ))}
          </ol>
        ) : (
          <p className="muted">{t.noneListed}</p>
        )}
      </div>

      {/* 6. Money */}
      <div className="nc-section">
        <div className="nc-label">6. {t.sections.money}</div>
        {card.money?.length ? (
          <ul className="nc-list">
            {card.money.map((item, idx) => (
              <li key={idx}>
                {item.status === 'verified' && <strong>{item.amount || ''}</strong>} {item.status === 'verified' ? item.text : ''}{' '}
                {item.status === 'check' && (
                  <span className="status-pill status-warn">{t.verifyBadge}</span>
                )}{' '}
                <CitationButton sourceIds={item.source_ids} onOpenReceipt={onOpenReceipt} />
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t.noneListed}</p>
        )}
      </div>

      {/* 7. Warnings & conditions */}
      <div className="nc-section">
        <div className="nc-label">7. {t.sections.warnings}</div>
        {card.warnings?.length ? (
          <ul className="nc-list">
            {card.warnings.map((item, idx) => (
              <li key={idx}>
                <span>{item.text}</span>{' '}
                <CitationButton sourceIds={item.source_ids} onOpenReceipt={onOpenReceipt} />
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t.noneListed}</p>
        )}
      </div>

      {/* 8. Footer: audio, calendar, source, language switch, disclaimer */}
      <div className="nc-section nc-footer">
        <div className="nc-label">8. {t.sections.footer}</div>

        {hasUnverifiedCriticalFact && (
          <p className="status-pill status-warn" style={{ marginBottom: 10 }}>{t.audioBlocked}</p>
        )}
        <AudioPlayer script={card.audio_script} language={lang} />

        <div className="row-actions" style={{ marginTop: 12 }}>
          {verifiedDeadline && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => downloadDeadlineIcs(card)}
            >
              {t.addCalendar}
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => onOpenReceipt?.(card.deadline?.source_ids?.[0] || 'S1')}
          >
            {t.viewSource}
          </button>
        </div>

        <div style={{ marginTop: 12 }}>
          <div className="muted" style={{ marginBottom: 6 }}>
            {t.languageLabel} {switchingLanguage ? `(${t.updating})` : ''}:
          </div>
          <div className="lang-chips" style={{ marginBottom: 6 }}>
            {LANGUAGES.map((l) => (
              <button
                key={l.code}
                type="button"
                disabled={switchingLanguage}
                className={`btn btn-sm ${lang === l.code ? 'btn-primary' : ''}`}
                onClick={() => onSwitchLanguage?.(l.code)}
              >
                {l.nativeName}
              </button>
            ))}
          </div>
        </div>

        {twoKeyNotes.length > 0 && (
          <div className="muted" style={{ marginTop: 8 }}>
            {t.verificationNotes}: {twoKeyNotes.join(' · ')}
          </div>
        )}

        {(lang !== 'en' || reviewStatus === 'unreviewed') && (
          <p className="muted" style={{ marginTop: 8, marginBottom: 4 }}>
            {t.unreviewedNote}
          </p>
        )}
        <p className="nc-disclaimer">{t.disclaimer}</p>
      </div>
    </article>
  )
}
