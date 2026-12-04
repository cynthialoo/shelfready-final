import { useEffect, useState } from "react";
import * as api from "./api.js";
import Icon from "./icons.jsx";
import { Dot, ExportBadge, Issue, Scope, pct } from "./ui.jsx";

const SOURCE = {
  generate: "generated", regenerate: "regenerated", repair: "auto-repaired", edit: "your edit", restore: "restored",
  regenerate_partial: "kept your approved items, rewrote the rest", optimize_shopper: "AI shopper rewrite", optimize_uniqueness: "uniqueness rewrite", optimize_both: "optimized",
};
const words = (t) => (t.match(/[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*/g) || []).length;

function FieldEditor({ f, value, onChange, issues, refs, keep, onKeep, canKeep }) {
  const isList = f.kind === "list" || (!f.kind && f.count);
  const list = isList ? (value || []) : [];
  const text = isList ? list.join("\n") : value || "";
  const items = list.filter((x) => x.trim());
  const fieldRefs = Object.entries(refs || {}).filter(([k]) => k === f.key || k.startsWith(`${f.key}[`))
    .flatMap(([, v]) => v);
  const setItem = (i, v) => onChange(list.map((x, n) => (n === i ? v : x)));
  const removeItem = (i) => { onChange(list.filter((_, n) => n !== i)); onKeep((keep || []).filter((_, n) => n !== i)); };
  const toggleItem = (i) => onKeep(list.map((_, n) => (n === i ? !(keep || [])[n] : !!(keep || [])[n])));
  return (
    <div className="field">
      <div className="field-head">
        <strong>{f.label}{f.required ? "" : " (optional)"}</strong>
        <span className="count">
          {isList ? `${items.length} items${f.max_count ? ` (${f.min_count ?? 0}–${f.max_count})` : f.count ? ` (${f.count})` : ""}` : (
            <>
              <span className={f.max_chars && text.length > f.max_chars ? "over" : ""}>
                {text.length}{f.max_chars ? ` / ${f.max_chars}` : ""} chars
              </span>
              {f.min_words ? <span className={words(text) < f.min_words ? "over" : ""}> · {words(text)} / {f.min_words}+ words</span> : null}
            </>
          )}
        </span>
      </div>
      {isList ? (
        <>
          {list.map((x, i) => (
            <div key={i} className={`item-row${(keep || [])[i] ? " kept" : ""}`}>
              <label className="keep" title="Keep this item when regenerating">
                <input type="checkbox" checked={!!(keep || [])[i]} disabled={!canKeep} onChange={() => toggleItem(i)} /> Keep
              </label>
              <textarea rows={Math.max(1, Math.ceil(x.length / 90))} value={x} onChange={(e) => setItem(i, e.target.value)} />
              <span className={`count${f.max_chars && x.length > f.max_chars ? " over" : ""}`}>{x.length}{f.max_chars ? `/${f.max_chars}` : ""}</span>
              <button className="small secondary" title="Remove this item" onClick={() => removeItem(i)}>×</button>
            </div>
          ))}
          <button className="small secondary" onClick={() => onChange([...list, ""])}>+ Add item</button>
        </>
      ) : (
        <div className={`item-row${keep ? " kept" : ""}`}>
          <label className="keep" title="Keep this text when regenerating">
            <input type="checkbox" checked={!!keep} disabled={!canKeep} onChange={() => onKeep(!keep)} /> Keep
          </label>
          <textarea rows={text.length > 150 ? 6 : 2} value={text} onChange={(e) => onChange(e.target.value)} />
        </div>
      )}
      {fieldRefs.length > 0 && (
        <p className="refs">Uses facts: {[...new Set(fieldRefs)].map((r) => <span key={r} className="tag">{r}</span>)}</p>
      )}
      {issues.map((i, n) => <Issue key={n} issue={i} />)}
    </div>
  );
}

function ImagesPanel({ productId, platformId, images, reload, run, busy, imageBackend }) {
  const [methods, setMethods] = useState(["paste"]);
  const [count, setCount] = useState(2);
  const [job, setJob] = useState(null);
  const main = images.filter((i) => i.kind === "main" && i.platform === platformId).slice(-1)[0];
  const scenes = images.filter((i) => i.kind === "scene");

  const makeMain = () => run(async () => { await api.makeMainImages(productId, [platformId]); await reload(); });
  const makeScenes = () => run(async () => {
    const r = await api.startScenes(productId, methods, count);
    setJob({ id: r.job_id, status: "queued" });
    await api.waitJob(r.job_id, (j) => setJob({ id: j.id, status: j.status }));
    setJob(null);
    await reload();
  });
  const toggle = (m) => setMethods(methods.includes(m) ? methods.filter((x) => x !== m) : [...methods, m]);

  return (
    <div className="panel">
      <h3>Images</h3>
      <div className="image-row">
        <div className="main-image">
          {main ? <img src={api.mediaUrl(main.url)} alt="main" /> : <div className="placeholder">No main image yet</div>}
          <button className="small" onClick={makeMain} disabled={busy}>{main ? "Remake" : "Make"} main image</button>
        </div>
        <div>
          {main && (
            <>
              <p><Dot status={main.meta.check.status} /> Main image check ({main.meta.check.metrics.width}×{main.meta.check.metrics.height}px,
                fill {pct(main.meta.check.metrics.fill_ratio)}, background match {pct(main.meta.check.metrics.background_match)},
                segmentation: {main.meta.segmenter})</p>
              {main.meta.check.issues.map((i, n) => <Issue key={n} issue={i} />)}
              <Scope scope={main.meta.check.scope} />
            </>
          )}
        </div>
      </div>
      <h4>Scene images <span className="hint">(lifestyle pictures for the gallery)</span></h4>
      <p className="hint">
        Each image takes about a minute (Stable Diffusion on this computer). Our method generates only the background and pastes the
        original product back, so the product itself is never redrawn. The other two methods redraw the product and are there for comparison.
        {imageBackend !== "diffusers" && " Image backend is demo: backgrounds are placeholders, not generated images."}
      </p>
      <div className="toolbar">
        {[["paste", "Background only + paste back (ours)"], ["controlnet", "ControlNet only"], ["img2img", "img2img"]].map(([m, label]) => (
          <label key={m} className="inline"><input type="checkbox" checked={methods.includes(m)} onChange={() => toggle(m)} /> {label}</label>
        ))}
        <label className="inline">Scenes per method
          <select value={count} onChange={(e) => setCount(Number(e.target.value))}>{[1, 2, 3].map((n) => <option key={n}>{n}</option>)}</select>
        </label>
        <button className="small" onClick={makeScenes} disabled={busy || methods.length === 0}>Generate scene images</button>
        {job && <span className="hint">Job {job.status}…</span>}
      </div>
      <div className="gallery">
        {scenes.map((s) => {
          const fid = s.meta.fidelity || {};
          const c = fid.checks || {};
          return (
            <figure key={s.id} className={fid.passed ? "pass" : "fail"}>
              <img src={api.mediaUrl(s.url)} alt={s.method} />
              <figcaption>
                <strong>{s.method === "paste" ? "ours" : s.method}</strong>{s.meta.placeholder ? " · placeholder" : ""}<br />
                {fid.passed ? "Fidelity passed" : "Fidelity failed"} · sim {c.similarity?.score} ({c.similarity?.backend}) ·
                ΔE {c.delta_e?.score} · OCR {c.ocr?.score ?? c.ocr?.status?.split(" (")[0]}
                {(s.meta.issues || []).filter((i) => i.level === "hard").map((i, n) => <span key={n} className="bad"> {i.message}</span>)}
              </figcaption>
            </figure>
          );
        })}
      </div>
    </div>
  );
}

function BestsellerRefs({ examples, info }) {
  return (
    <details className="panel">
      <summary>Bestseller references used{info.leaf_category ? ` (${info.leaf_category})` : ""}: {examples?.length || 0}</summary>
      {!examples?.length ? <p className="hint">{info.note || "No similar bestsellers found for this category"}. The copy was written from the fact card only.</p> : (
        <ul>{examples.map((e, i) => <li key={i}>{e.title} <span className="hint">similarity {e.similarity}</span></li>)}</ul>
      )}
      <p className="hint">Style only: no facts are taken from these listings.</p>
      {info.terms_on_card?.length > 0 && <p>Stated clearly because bestsellers mention them and your facts include them: {info.terms_on_card.join(", ")}</p>}
      {info.ask_seller?.length > 0 && <p className="issue soft">Similar bestsellers often mention: {info.ask_seller.join(", ")}. If true for your product, add them to the fact card; they are not written into the copy.</p>}
    </details>
  );
}

function OptimizePanel({ productId, platformId, run, busy, onApply }) {
  const [mode, setMode] = useState("both");
  const [split, setSplit] = useState("dev");
  const [quick, setQuick] = useState(true);
  const [result, setResult] = useState(null);
  const [status, setStatus] = useState("");

  const start = () => run(async () => {
    setResult(null);
    const r = await api.startOptimize(productId, platformId, mode, split, quick);
    const res = await api.waitJob(r.job_id, (j) => setStatus(j.progress || j.status));
    setStatus("");
    setResult(res);
  });

  return (
    <div className="panel">
      <h3>Optimize</h3>
      <p className="hint">
        AI shopper <span className="pill warn">Experimental</span>: checks how often a simulated shopping assistant puts this listing in its top 3 of 10, and adds
        confirmed facts the shoppers ask about. Uniqueness: compares the listing with about 20 similar listings and
        replaces claims everyone makes with facts that similar listings mention less often. Both: shopper first, then
        uniqueness. Rewrites only use confirmed facts and are checked again.
      </p>
      <p className="hint">Simulated shopper results vary between runs and are for reference only. In our tests, rewriting did not reliably raise the top-3 rate.</p>
      <div className="toolbar">
        <select value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="both">AI shopper, then uniqueness</option>
          <option value="shopper">AI shopper only</option>
          <option value="uniqueness">Uniqueness only</option>
        </select>
        <label className="inline"><input type="radio" checked={split === "dev"} onChange={() => setSplit("dev")} /> Development questions and models</label>
        <label className="inline"><input type="radio" checked={split === "final"} onChange={() => setSplit("final")} /> Final test (held-out)</label>
        <label className="inline"><input type="checkbox" checked={quick && split !== "final"} disabled={split === "final"}
          onChange={(e) => setQuick(e.target.checked)} /> Quick estimate</label>
        <button className="small" onClick={start} disabled={busy}>Run</button>
        {status && <span className="hint">{status}…</span>}
      </div>
      {split === "final" && <p className="issue soft">Held-out questions and the held-out model are for the final evaluation only. Do not tune the listing on these results.</p>}
      {result && (
        <>
          {result.stages.map((s) => s.stage === "ai_shopper" ? (
            <div key="s" className="result">
              <h4>AI shopper {s.quick && <span className="pill">quick estimate</span>} <span className="pill warn">Experimental</span> {s.synthetic && <span className="pill warn">synthetic reference data</span>}</h4>
              {s.quick && <p className="hint">Quick estimate: few questions, one model, two orders. Use it to compare versions, not as a final number; the full run is in the evaluation scripts.</p>}
              {s.warning && <p className="issue soft">{s.warning}</p>}
              {s.status === "unavailable" ? (
                <p className="issue hard">{s.message} The listing was not changed.</p>
              ) : (<>
              {s.status === "partial" && <p className="issue soft">{s.message}</p>}
              <p>Top-3 rate {pct(s.before.top3_rate)} → <strong>{pct(s.after.top3_rate)}</strong> (chance level {pct(s.before.chance_top3)}),
                top-1 {pct(s.before.top1_rate)} → {pct(s.after.top1_rate)}. {s.before.trials} trials:
                {" "}{s.before.questions.length} questions × {s.before.models.length} model(s) × {s.before.shuffles} orders.</p>
              <table className="mini"><thead><tr><th>Model</th><th>Role</th><th>Top-3 before</th><th>after</th><th>First position chosen</th></tr></thead>
                <tbody>{Object.entries(s.before.per_model).map(([m, v]) => (
                  <tr key={m}><td>{m}</td><td>{v.role}</td><td>{pct(v.top3_rate)}</td><td>{pct(s.after.per_model[m]?.top3_rate)}</td><td>{pct(v.first_position_rate)}</td></tr>
                ))}</tbody></table>
              <p><strong>Added (confirmed facts the shoppers care about):</strong> {s.diagnosis.missing.length ? s.diagnosis.missing.map((m) => `${m.label}: ${m.value}`).join("; ") : "nothing missing"}</p>
              {s.diagnosis.ask_seller.length > 0 && <p className="issue soft">Shoppers also ask about: {s.diagnosis.ask_seller.map((a) => a.label).join(", ")}. Add them to the fact card if they are true.</p>}
              {s.diagnosis.not_chosen_reasons.length > 0 && <details><summary>Why we were not chosen</summary><ul>{s.diagnosis.not_chosen_reasons.map((r, i) => <li key={i}>{r}</li>)}</ul></details>}
              <p className="hint">New unsupported statements from this rewrite: {s.new_unsupported}. {s.before.note}</p>
              </>)}
            </div>
          ) : (
            <div key="u" className="result">
              <h4>Uniqueness {s.synthetic && <span className="pill warn">synthetic reference data</span>}</h4>
              {s.warning && <p className="issue soft">{s.warning}</p>}
              {s.before.similarity.backend?.includes("not installed") && <p className="issue soft">{s.before.similarity.backend}</p>}
              <p>Mean similarity to {s.before.competitors} similar listings {s.before.similarity.mean} → <strong>{s.after.similarity.mean}</strong>
                {s.relative_similarity_drop !== null && (s.relative_similarity_drop >= 0
                  ? ` (${pct(s.relative_similarity_drop)} lower)` : ` (${pct(-s.relative_similarity_drop)} higher)`)}; max {s.before.similarity.max} → {s.after.similarity.max}.
                Basic facts kept: {pct(s.retention.retention)}. <span className="hint">({s.before.similarity.backend})</span></p>
              <p><strong>Claims most similar listings make:</strong></p>
              <ul>{s.before.common_claims.clusters.filter((c) => c.common).map((c) => <li key={c.id}>“{c.example}” — {pct(c.share)} of listings</li>)}</ul>
              {s.before.common_claims.generic_items.length > 0 && <p>Your generic items: {s.before.common_claims.generic_items.map((g) => `“${g.text}”`).join(", ")}</p>}
              <table className="mini"><thead><tr><th>Fact</th><th>Value</th><th>Uniqueness</th><th>Review interest</th><th>Sentiment</th><th>Score</th></tr></thead>
                <tbody>{s.before.attributes.attributes.slice(0, 8).map((a, i) => (
                  <tr key={i}><td>{a.label}</td><td>{a.value}</td><td>{pct(a.uniqueness)} <span className="hint">{a.wording}</span></td>
                    <td>{pct(a.review_interest)}</td><td>{a.review_sentiment ?? "–"}</td><td>{a.score}</td></tr>
                ))}</tbody></table>
              {s.before.attributes.note && <p className="hint">{s.before.attributes.note}</p>}
            </div>
          ))}
          <h4>Proposed copy <Dot status={result.check.status} /> {result.check.score}</h4>
          <pre>{Object.entries(result.fields).map(([k, v]) => `[${k}]\n${Array.isArray(v) ? v.map((x) => `- ${x}`).join("\n") : v}`).join("\n\n")}</pre>
          {result.check.issues.map((i, n) => <Issue key={n} issue={i} />)}
          <button onClick={() => onApply(result.fields, `optimize_${mode}`)} disabled={busy}>Save as new version</button>
        </>
      )}
    </div>
  );
}

export default function EditStep({ productId, platforms, listings, setListings, mode, health, busy, run, images,
                                   reloadProduct, onBack, onNext }) {
  const ids = Object.keys(listings);
  const [tab, setTab] = useState(ids[0]);
  const [drafts, setDrafts] = useState({});
  const [history, setHistory] = useState(null);
  const [panel, setPanel] = useState("copy");
  const [keeps, setKeeps] = useState({});          // platform -> field -> [bool per item] | bool
  useEffect(() => { if (!listings[tab]) setTab(ids[0]); }, [ids.join()]);

  const item = listings[tab];
  if (!item) return null;
  const profile = platforms.find((p) => p.id === tab);
  const draft = drafts[tab] || item.fields;
  const dirty = !!drafts[tab];

  const setField = (key, value) => setDrafts({ ...drafts, [tab]: { ...draft, [key]: value } });
  const update = (view, keepTicks = false) => {
    setListings((l) => ({ ...l, [tab]: view })); setDrafts((d) => ({ ...d, [tab]: undefined }));
    if (!keepTicks) setKeeps((k) => ({ ...k, [tab]: {} }));        // new text from elsewhere: ticks start over
  };
  const keep = keeps[tab] || {};
  const setKeep = (key, v) => setKeeps({ ...keeps, [tab]: { ...keep, [key]: v } });
  const listKey = (f) => f.kind === "list" || (!f.kind && f.count);
  const nKept = profile.fields.reduce((n, f) => n + (listKey(f) ? (keep[f.key] || []).filter(Boolean).length : keep[f.key] ? 1 : 0), 0);
  const nTotal = profile.fields.reduce((n, f) => n + (listKey(f) ? (item.fields[f.key] || []).length : item.fields[f.key] ? 1 : 0), 0);
  const regenerateRest = () => run(async () => {
    update(await api.regenerateUnapproved(productId, tab, keepBody()), true);
  });
  const cleanFields = (f) => Object.fromEntries(Object.entries(f).map(([k, v]) => [k, Array.isArray(v) ? v.filter((x) => x.trim()) : v]));

  const save = () => run(async () => update(await api.saveListing(productId, tab, cleanFields(draft))));
  const regenerate = () => run(async () => { const r = await api.generateListing(productId, [tab], true); update(r[tab]); });
  const keepBody = () => Object.fromEntries(profile.fields.filter((f) => item.fields[f.key] != null).map((f) => [f.key,
    listKey(f) ? (keep[f.key] || []).flatMap((on, i) => (on ? [i] : [])) : !!keep[f.key]]));
  const doRepair = (soft) => run(async () => update(await api.repair(productId, tab, soft, nKept ? keepBody() : null), true));
  const showHistory = () => run(async () => setHistory(await api.listingHistory(productId, tab)));
  const restore = (v) => run(async () => { update(await api.restoreVersion(productId, tab, v)); setHistory(null); });
  const apply = (fields, source) => run(async () => { update(await api.saveListing(productId, tab, fields, source, "from optimize panel")); setPanel("copy"); });

  const issuesFor = (key) => (item.check.issues || []).filter((i) => i.field === key);
  const other = (item.check.issues || []).filter((i) => !profile.fields.some((f) => f.key === i.field));

  return (
    <section>
      <h2>Generate & edit</h2>
      <div className="tabs">
        {ids.map((pid) => (
          <button key={pid} className={pid === tab ? "on" : ""} onClick={() => { setTab(pid); setHistory(null); }}>
            {listings[pid].platform} <Dot status={listings[pid].check.status} /> {listings[pid].check.score}
            {listings[pid].stale && " · stale"}{drafts[pid] && " · unsaved"}
          </button>
        ))}
      </div>
      <div className="subtabs">
        {[["copy", "Copy"], ["images", "Images"], ["optimize", "Optimize"]].map(([k, l]) => (
          <button key={k} className={panel === k ? "on" : ""} onClick={() => setPanel(k)}>{l}</button>
        ))}
      </div>

      {panel === "copy" && (
        <>
          <div className="status-grid">
            <div><span>Score</span><strong><Dot status={item.check.status} /> {item.check.score} / 100</strong></div>
            <div><span>Must-fix problems</span><strong className={item.check.must_fix ? "bad" : ""}>{item.check.must_fix ?? 0}</strong></div>
            <div><span>Version</span><strong>v{item.version} · {SOURCE[item.source] || item.source}</strong></div>
            <div><span>Written from</span><strong>fact card v{item.facts_version} · rules {item.profile_version}</strong></div>
            <div><span>Export</span><strong><ExportBadge status={item.export_status} /></strong></div>
          </div>
          {item.stale && <p className="issue soft">The fact card changed after this version. Regenerate or re-check.</p>}
          <div className="action-cards">
            <div className="action-card ac-save">
              <div className="ac-head"><span className="ac-icon"><Icon name="save" size={22} stroke={1.5} /></span><span className="ac-step">1</span><strong>Save your edits</strong></div>
              <p className="ac-what">Save your edits, then re-check.</p>
              <div className="ac-buttons">
                <button className="small" onClick={save} disabled={busy || !dirty}><Icon name="check" size={16} stroke={2} />Save changes and check</button>
                {!dirty && <span className="ac-why">Nothing changed yet</span>}
                {dirty && <button className="small secondary" onClick={() => setDrafts({ ...drafts, [tab]: undefined })}><Icon name="undo" size={16} stroke={1.8} />Discard edits</button>}
              </div>
            </div>
            <div className="action-card ac-fix">
              <div className="ac-head"><span className="ac-icon"><Icon name="repair" size={22} stroke={1.5} /></span><span className="ac-step">2</span><strong>Fix problems</strong></div>
              <p className="ac-what">Repair failing fields, up to 3 tries.</p>
              <div className="ac-buttons">
                <button className="small secondary" onClick={() => doRepair(false)} disabled={busy || dirty || !item.check.must_fix}><Icon name="repair" size={16} stroke={1.8} />Auto-fix must-fix problems</button>
                {!item.check.must_fix && !dirty && <span className="ac-why">No must-fix problems</span>}
                <button className="small secondary" onClick={() => doRepair(true)} disabled={busy || dirty}><Icon name="unique" size={16} stroke={1.8} />Also fix suggestions</button>
                {dirty && <span className="ac-why">Save your edits first</span>}
              </div>
            </div>
            <div className="action-card ac-rewrite">
              <div className="ac-head"><span className="ac-icon"><Icon name="refresh" size={22} stroke={1.5} /></span><span className="ac-step">3</span><strong>Rewrite</strong></div>
              <p className="ac-what">Rewrite all, or only unticked items.</p>
              <div className="ac-buttons">
                <button className="small secondary" onClick={regenerate} disabled={busy}><Icon name="refresh" size={16} stroke={1.8} />Regenerate all</button>
                <button className="small secondary" onClick={regenerateRest} disabled={busy || dirty || nKept === 0 || nKept === nTotal}
                  title="Tick Keep on the items you like first"><Icon name="keep" size={16} stroke={1.8} />Keep {nKept} ticked, rewrite the other {nTotal - nKept}</button>
                {!dirty && nKept === 0 && <span className="ac-why">Tick Keep below first</span>}
                {!dirty && nKept > 0 && nKept === nTotal && <span className="ac-why">Everything is ticked</span>}
                {dirty && <span className="ac-why">Save your edits first</span>}
              </div>
            </div>
            <div className="action-card ac-history">
              <div className="ac-head"><span className="ac-icon"><Icon name="history" size={22} stroke={1.5} /></span><strong>History</strong></div>
              <p className="ac-what">View or restore saved versions.</p>
              <div className="ac-buttons">
                <button className="small secondary" onClick={showHistory} disabled={busy}><Icon name="history" size={16} stroke={1.8} />Versions</button>
              </div>
            </div>
          </div>
          <p className="hint">Edit any text directly, or tick <strong>Keep</strong> on the items you like and let the next round rewrite only the others.
            {dirty && " Save your edits first."}</p>
          {mode === "demo" && <p className="hint">Demo mode writes from a fixed template of the confirmed facts, so regenerating gives the same text.</p>}
          {item.partial && <p className="hint">Kept {item.partial.kept} approved item(s); rewrote {item.partial.rewritten}.</p>}
          {item.repair && (
            <p className="hint">Auto-repair: {item.repair.status === "passed" ? "fixed" : "needs your review"} after {item.repair.attempts} attempt(s)
              (max {health?.max_repairs}). {item.repair.rounds?.map((r) => `#${r.attempt}: ${r.must_fix} must-fix`).join(" → ")}
              {item.repair.stopped_early && " Stopped early: no further improvement."}
              {item.repair.remaining?.length > 0 && ` Remaining: ${item.repair.remaining.join("; ")}`}</p>
          )}
          {item.bestsellers && Object.keys(item.bestsellers).length > 0 && <BestsellerRefs examples={item.rag_examples} info={item.bestsellers} />}
          {history && (
            <div className="panel">
              <h4>Versions</h4>
              <table className="mini"><tbody>{history.map((h) => (
                <tr key={h.version}><td>v{h.version}</td><td>{SOURCE[h.source] || h.source}</td><td><Dot status={h.check.status} /> {h.check.score}</td>
                  <td>{h.note}</td><td>{h.version !== item.version && <button className="small secondary" onClick={() => restore(h.version)}>Restore</button>}</td></tr>
              ))}</tbody></table>
            </div>
          )}
          <div className="edit-fields">
              {profile.fields.map((f) => (
                <FieldEditor key={tab + f.key} f={f} value={draft[f.key]} onChange={(v) => setField(f.key, v)}
                  issues={dirty ? [] : issuesFor(f.key)} refs={dirty ? {} : item.check.fact_refs}
                  keep={keep[f.key]} onKeep={(v) => setKeep(f.key, v)} canKeep={!busy} />
              ))}
              {dirty && <p className="issue soft">You have unsaved edits. Save to check them; the export uses saved versions only.</p>}
              {!dirty && other.length > 0 && <><h4>Other findings</h4>{other.map((i, n) => <Issue key={n} issue={i} />)}</>}
              {!dirty && <Scope scope={item.check.scope} />}
          </div>
        </>
      )}
      {panel === "images" && (
        <ImagesPanel productId={productId} platformId={tab} images={images} reload={reloadProduct} run={run} busy={busy}
          imageBackend={health?.image_backend} />
      )}
      {panel === "optimize" && <OptimizePanel productId={productId} platformId={tab} run={run} busy={busy} onApply={apply} />}

      <div>
        <button className="secondary" onClick={onBack}>Back</button>
        <button onClick={onNext} disabled={Object.values(drafts).some(Boolean)}>Go to check & export</button>
      </div>
    </section>
  );
}
