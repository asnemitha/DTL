import { useState } from 'react'
import { LABELS } from '../i18n/labels.js'

export default function EligibilityCheck({ appliesTo = [], language = 'en' }) {
  const questions = appliesTo.slice(0, 3)
  const [answers, setAnswers] = useState({})
  const t = LABELS[language] || LABELS.en

  if (!questions.length) return null

  const setChoice = (idx, val) => {
    setAnswers((prev) => ({ ...prev, [idx]: val }))
  }

  const answeredCount = Object.keys(answers).length
  const anyNo = Object.values(answers).includes('no')
  const allYes = answeredCount === questions.length && Object.values(answers).every((v) => v === 'yes')

  return (
    <section className="card">
      <div className="card-header-row">
        <h2>{t.eligibility.title}</h2>
        <span className="status-pill status-warn">{t.eligibility.helperOnly}</span>
      </div>
      <p className="muted" style={{ marginTop: 0 }}>
        {t.eligibility.subtitle(questions.length)}
      </p>

      <div className="list-stack">
        {questions.map((item, idx) => (
          <div key={idx} className="item-box">
            <div style={{ marginBottom: 8 }}>
              <strong>Q{idx + 1}.</strong> {t.eligibility.questionPrefix} <em>{item.text}</em>?
            </div>
            <div className="row-actions">
              {['yes', 'no', 'unsure'].map((choice) => (
                <button
                  key={choice}
                  type="button"
                  className={`btn btn-sm ${answers[idx] === choice ? 'btn-primary' : ''}`}
                  onClick={() => setChoice(idx, choice)}
                >
                  {choice === 'yes' ? t.eligibility.yes : choice === 'no' ? t.eligibility.no : t.eligibility.unsure}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>

      {answeredCount > 0 && (
        <div style={{ marginTop: 12 }}>
          {anyNo ? (
            <span className="status-pill status-warn">{t.eligibility.anyNo}</span>
          ) : allYes ? (
            <span className="status-pill status-ok">{t.eligibility.allYes}</span>
          ) : (
            <span className="status-pill status-warn">{t.eligibility.someUnsure}</span>
          )}
        </div>
      )}
    </section>
  )
}
