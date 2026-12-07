import { useEffect, useRef } from 'react'
import { LABELS } from '../i18n/labels.js'

export default function ReceiptView({
  sentences = [],
  highlightedId,
  onSelectSentence,
  onBackToCard,
  language = 'en',
}) {
  const rowRefs = useRef({})
  const t = LABELS[language] || LABELS.en

  useEffect(() => {
    if (highlightedId && rowRefs.current[highlightedId]) {
      rowRefs.current[highlightedId].scrollIntoView({
        behavior: 'smooth',
        block: 'center',
      })
    }
  }, [highlightedId])

  const activeSentence = sentences.find((s) => s.id === highlightedId) || sentences[0] || null

  return (
    <section className="card">
      <div className="card-header-row">
        <div>
          <h2>{t.receipts.title(sentences.length)}</h2>
          <p className="muted" style={{ margin: '2px 0 0' }}>
            {t.receipts.subtitle}
          </p>
        </div>
        {onBackToCard && (
          <button type="button" className="btn btn-sm" onClick={onBackToCard}>
            {t.receipts.backToCard}
          </button>
        )}
      </div>

      {activeSentence?.bbox && (
        <div className="receipt-locator">
          <div>
            <strong>
              {t.receipts.selected}: {activeSentence.id} ({t.receipts.page} {activeSentence.page} · {activeSentence.source})
            </strong>
            <div className="muted">
              {t.receipts.pageRegion}: x={Math.round(activeSentence.bbox.x0 * 100)}%–
              {Math.round(activeSentence.bbox.x1 * 100)}%, y=
              {Math.round(activeSentence.bbox.y0 * 100)}%–
              {Math.round(activeSentence.bbox.y1 * 100)}%
            </div>
          </div>
          <div className="page-minimap" aria-label="Highlighted region on page">
            <div
              className="page-minimap-box"
              style={{
                left: `${activeSentence.bbox.x0 * 100}%`,
                top: `${activeSentence.bbox.y0 * 100}%`,
                width: `${Math.max((activeSentence.bbox.x1 - activeSentence.bbox.x0) * 100, 4)}%`,
                height: `${Math.max((activeSentence.bbox.y1 - activeSentence.bbox.y0) * 100, 4)}%`,
              }}
            />
          </div>
        </div>
      )}

      {!sentences.length ? (
        <p className="muted">{t.receipts.empty}</p>
      ) : (
        <div className="list-stack" style={{ marginTop: 12 }}>
          {sentences.map((sent) => {
            const isSelected = sent.id === highlightedId
            return (
              <div
                key={sent.id}
                ref={(el) => {
                  rowRefs.current[sent.id] = el
                }}
                onClick={() => onSelectSentence?.(sent.id)}
                className={`item-box receipt-item ${isSelected ? 'receipt-active' : ''}`}
              >
                <div className="item-meta">
                  <span className="id-badge">{sent.id}</span>
                  <span>{t.receipts.page} {sent.page}</span>
                  <span>{sent.source}</span>
                </div>
                <div>{sent.text}</div>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}
