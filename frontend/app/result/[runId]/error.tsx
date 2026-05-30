"use client";

export default function ResultErrorPage({
  error,
  reset
}: {
  error: Error;
  reset: () => void;
}) {
  return (
    <main className="panel stack">
      <div>
        <p className="eyebrow">Result Error</p>
        <h2 className="section-title">结果页加载失败</h2>
        <p className="muted">{error.message}</p>
      </div>
      <div className="actions">
        <button className="btn" type="button" onClick={() => reset()}>
          重试
        </button>
      </div>
    </main>
  );
}
