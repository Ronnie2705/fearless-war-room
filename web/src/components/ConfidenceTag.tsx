export function ConfidenceTag({ low }: { low: boolean }) {
  return low ? <span className="confidence-tag">low sample</span> : null;
}

export function SampleText({ n, low }: { n: number; low: boolean }) {
  return (
    <span className="sample-text">
      n = {n} {n === 1 ? "game" : "games"}
      <ConfidenceTag low={low} />
    </span>
  );
}