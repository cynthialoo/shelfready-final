// Small shared pieces used by several steps.

export const SOURCE_LABEL = {
  seller: "Seller", photo: "From photo", inferred: "Inferred",
  model_lookup: "Model lookup", competitor_ref: "Competitor reference", sample: "Sample",
};

export const CATEGORY_LABEL = {
  compliance: "Platform rules", fact: "Facts", consistency: "Across platforms", image: "Images",
};

// nested scope entries (e.g. judge sentences: {sent: 4, skipped: 2}) read as "sent 4, skipped 2"
const scopeValue = (v) => (v && typeof v === "object"
  ? Object.entries(v).map(([a, b]) => `${a.replace(/_/g, " ")} ${typeof b === "object" ? JSON.stringify(b) : b}`).join(", ")
  : v);

export function Dot({ status }) {
  return <span className={`dot ${status || ""}`} aria-label={status} />;
}

export function Issue({ issue }) {
  const where = issue.where && issue.where !== issue.field ? ` (${issue.where})` : "";
  return (
    <p className={`issue ${issue.level}`}>
      <span className="issue-cat">{CATEGORY_LABEL[issue.category] || "Rule"}{where}</span> {issue.message}
    </p>
  );
}

export function Issues({ issues }) {
  if (!issues || issues.length === 0) return <p className="issue ok">No problems found by the checks that ran.</p>;
  return issues.map((i, n) => <Issue key={n} issue={i} />);
}

export const EXPORT_LABEL = {
  approved: "Ready to export",
  draft_with_warnings: "Draft: has must-fix problems",
};

export function ExportBadge({ status }) {
  const cls = status === "approved" ? "ok" : status?.startsWith("stale") ? "stale" : "warn";
  return <span className={`pill ${cls}`}>{EXPORT_LABEL[status] || (status?.startsWith("stale") ? "Stale: fact card changed" : status)}</span>;
}

export function Scope({ scope }) {
  if (!scope) return null;
  return (
    <p className="hint scope">
      What was checked: {Object.entries(scope).map(([k, v]) => `${k.replace(/_/g, " ")}: ${scopeValue(v)}`).join(" · ")}
    </p>
  );
}

export const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 1000) / 10}%`);
