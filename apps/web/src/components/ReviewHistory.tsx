import { StatusBadge } from "./StatusBadge";
import type { ReviewDecision } from "./DecisionBar";

export interface HistoryEntry {
  imageId: string;
  filename: string;
  revision: number;
  decision: ReviewDecision;
  createdAt: string;
}

export function ReviewHistory({ entries }: { entries: HistoryEntry[] }) {
  return (
    <section className="review-history" aria-labelledby="review-history-title">
      <header><h2 id="review-history-title">本頁已儲存的人工處置</h2></header>
      {entries.length ? (
        <ol>
          {entries.map((entry) => (
            <li key={`${entry.imageId}:${entry.revision}`}>
              <div className="review-history-image">
                <strong>{entry.filename}</strong>
                <small className="mono-label">Item {entry.imageId}</small>
              </div>
              <StatusBadge kind="human" value={entry.decision} />
              <span>Revision {entry.revision}</span>
              <time dateTime={entry.createdAt}>{new Date(entry.createdAt).toLocaleString("zh-TW")}</time>
            </li>
          ))}
        </ol>
      ) : (
        <p>本頁尚未儲存人工處置。</p>
      )}
    </section>
  );
}
