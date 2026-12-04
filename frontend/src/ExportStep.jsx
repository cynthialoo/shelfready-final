import { useState } from "react";
import * as api from "./api.js";
import Icon from "./icons.jsx";
import { CATEGORY_LABEL, Dot, ExportBadge, Issues, Scope } from "./ui.jsx";

export default function ExportStep({ productId, platforms, listings, setListings, images, busy, run, onBack }) {
  const [shown, setShown] = useState("");
  const [ld, setLd] = useState(null);
  const customIds = Object.keys(listings).filter((pid) => platforms.find((p) => p.id === pid)?.custom);

  const recheck = () => run(async () => {
    const r = await api.checkConsistency(productId);
    const next = { ...listings };
    Object.entries(r.platforms).forEach(([pid, check]) => { if (next[pid]) next[pid] = { ...next[pid], check }; });
    setListings(next);
  });
  const show = (format) => run(async () => { setLd(null); setShown(await api.exportText(productId, format)); });
  const showLd = (pid) => run(async () => { setShown(""); setLd(await api.exportJsonLd(productId, pid)); });

  const imageIssues = images.filter((i) => i.kind !== "original").flatMap((i) =>
    (i.kind === "main" ? i.meta.check?.issues || [] : (i.meta.issues || []).filter((x) => x.level === "hard"))
      .map((x) => ({ ...x, where: `${i.kind} ${i.platform || i.method}` })));

  const entries = Object.entries(listings);
  const withIssues = entries.filter(([, item]) => (item.check.issues || []).length > 0);
  const firstScope = entries[0]?.[1].check.scope;
  const customs = customIds.map((pid) => [pid, listings[pid]]);

  return (
    <section>
      <h2>Check & export</h2>
      <p className="hint">Checks cover the configured platform rules, the confirmed fact card and consistency between
        platforms. Green does not guarantee that a marketplace accepts the listing.</p>

      <div className="sub-head">
        <p className="sub-h">1 · Check every platform</p>
        <button className="small secondary icon-btn" onClick={recheck} disabled={busy}><Icon name="refresh" size={16} stroke={1.8} />Re-run cross-platform check</button>
      </div>
      <div className="check-table" role="table">
        <div className="ct-row ct-head" role="row"><span>Platform</span><span>Score</span><span>Must-fix</span><span>Version</span><span>Export</span></div>
        {entries.map(([pid, item]) => (
          <div key={pid} className="ct-row" role="row">
            <span className="ct-name"><Dot status={item.check.status} /> {item.platform}</span>
            <span className="ct-mono">{item.check.score} / 100</span>
            <span className={`ct-mono${item.check.must_fix ? " bad" : ""}`}>{item.check.must_fix ?? 0}</span>
            <span className="ct-mono">v{item.version}</span>
            <span><ExportBadge status={item.export_status} /></span>
          </div>
        ))}
      </div>
      {withIssues.length === 0 && <Issues issues={[]} />}
      {withIssues.map(([pid, item]) => {
        const groups = {};
        (item.check.issues || []).forEach((i) => { (groups[i.category || "compliance"] ||= []).push(i); });
        return (
          <div key={pid} className="checklist">
            <h3><Dot status={item.check.status} /> {item.platform}: {item.check.score} / 100 · v{item.version} <ExportBadge status={item.export_status} /></h3>
            <p className="hint">Must-fix problems: {item.check.must_fix ?? 0}</p>
            {Object.entries(groups).map(([cat, list]) => (
              <div key={cat}><h4>{CATEGORY_LABEL[cat] || cat}</h4><Issues issues={list} /></div>
            ))}
          </div>
        );
      })}
      {imageIssues.length > 0 && (
        <div className="checklist"><h3>Images</h3><Issues issues={imageIssues} /></div>
      )}
      <Scope scope={firstScope} />

      <div className="sub-head export-head">
        <p className="sub-h">2 · Export</p>
      </div>
      <p className="hint">Exports use the latest saved version of each platform. Versions with must-fix problems are marked as drafts.</p>
      <div className="action-cards export-cards">
        <div className="action-card ac-mono">
          <div className="ac-head"><strong>Preview text</strong></div>
          <p className="ac-what">The final copy for every platform.</p>
          <div className="ac-buttons"><button className="small secondary" onClick={() => show("text")} disabled={busy}>Show text</button></div>
        </div>
        <div className="action-card ac-mono">
          <div className="ac-head"><strong>Check report</strong></div>
          <p className="ac-what">What was checked and what passed.</p>
          <div className="ac-buttons"><button className="small secondary" onClick={() => show("report")} disabled={busy}>Show check report</button></div>
        </div>
        <div className="action-card ac-mono">
          <div className="ac-head"><strong>Spreadsheet</strong></div>
          <p className="ac-what">One row per field; opens in Excel.</p>
          <div className="ac-buttons"><a className="button small secondary" href={api.exportUrl(productId, "csv")}>Download CSV</a></div>
        </div>
        <div className="action-card ac-mono">
          <div className="ac-head"><strong>Everything</strong></div>
          <p className="ac-what">Text, CSV, images and the check report.</p>
          <div className="ac-buttons"><a className="button small secondary" href={api.exportUrl(productId, "zip")}>Download ZIP</a></div>
        </div>
        {customs.map(([pid, item]) => (
          <div key={pid} className="action-card ac-mono">
            <div className="ac-head"><strong>{item.platform}</strong></div>
            <p className="ac-what">Structured data and an HTML block for your own site.</p>
            <div className="ac-buttons">
              <button className="small secondary" onClick={() => showLd(pid)} disabled={busy}>JSON-LD</button>
              <a className="button small secondary" href={api.exportUrl(productId, "html") + `&platform=${pid}`} target="_blank" rel="noreferrer">HTML block</a>
            </div>
          </div>
        ))}
      </div>
      {shown && <pre>{shown}</pre>}
      {ld && (
        <>
          <pre>{JSON.stringify(ld.jsonld, null, 2)}</pre>
          <p className={ld.validation.rich_result_eligible ? "issue ok" : "issue soft"}>
            {ld.validation.valid_schema_org_product ? "Valid schema.org Product." : `Missing: ${ld.validation.missing_required.join(", ")}`}
            {" "}{ld.validation.note}
          </p>
        </>
      )}
      <div className="step-nav"><button className="secondary" onClick={onBack}>Back to edit</button></div>
    </section>
  );
}
