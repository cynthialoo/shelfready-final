import { useEffect, useState } from "react";
import Icon from "./icons.jsx";
import { SOURCE_LABEL } from "./ui.jsx";

// Fact card fields: [name in code, label on the page, field type]
export const FACT_FIELDS = [
  ["product_name", "Product name", "photo"],
  ["brand", "Brand", "seller"],
  ["model", "Model", "seller"],
  ["color", "Color", "photo"],
  ["material", "Material", "photo"],
  ["shape", "Shape", "photo"],
  ["pattern", "Pattern", "photo"],
  ["category", "Category", "inferred"],
  ["target_audience", "Target audience", "inferred"],
  ["use_scenarios", "Use scenarios", "inferred"],
  ["dimensions", "Dimensions", "seller"],
  ["weight", "Weight", "seller"],
  ["capacity", "Capacity", "seller"],
  ["origin", "Origin", "seller"],
];

// Groups for the left-hand guide; they follow the order of FACT_FIELDS (presentation only).
const GROUPS = [
  ["identity", "Identity", ["product_name", "brand", "model"]],
  ["appearance", "Appearance", ["color", "material", "shape", "pattern"]],
  ["market", "Market", ["category", "target_audience", "use_scenarios"]],
  ["specs", "Specs", ["dimensions", "weight", "capacity", "origin"]],
];

// Decide which color a fact card row shows
function factStatus(fact, type) {
  if (!fact.value) return type === "seller" ? "red" : "empty";
  return fact.confirmed ? "green" : "yellow";
}

// Confirmed facts, counted like the backend's word-minimum check (review.completeness): fields + key features
export function confirmedCount(facts) {
  if (!facts) return 0;
  return FACT_FIELDS.filter(([k]) => facts[k]?.value && facts[k].confirmed).length +
    facts.key_features.filter((f) => f.text?.trim() && f.confirmed).length;
}

export default function ProductStep({ busy, onExtract, facts, setFacts, problems, onSave, images, mediaUrl, platforms = [] }) {
  const [input, setInput] = useState({ files: [], description: "", brand: "", model: "" });
  const [guide, setGuide] = useState("identity");   // which fact card group is on screen (left-hand guide)
  const hasFacts = !!facts;
  useEffect(() => {
    if (!hasFacts || !("IntersectionObserver" in window)) return undefined;
    const obs = new IntersectionObserver((entries) => {
      const vis = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (vis.length) setGuide(vis[0].target.dataset.guide);
    }, { rootMargin: "-25% 0px -65% 0px" });
    document.querySelectorAll("[data-guide]").forEach((el) => obs.observe(el));
    return () => obs.disconnect();
  }, [hasFacts]);

  const updateFact = (key, value) =>
    setFacts({ ...facts, [key]: { value, source: "seller", confirmed: true, note: null } });
  const confirmFact = (key) => setFacts({ ...facts, [key]: { ...facts[key], confirmed: true } });
  const confirmAll = () => {
    const next = { ...facts };
    FACT_FIELDS.forEach(([k]) => { if (next[k].value) next[k] = { ...next[k], confirmed: true }; });
    next.key_features = next.key_features.map((f) => ({ ...f, confirmed: true }));
    setFacts(next);
  };
  const setFeature = (i, patch) =>
    setFacts({ ...facts, key_features: facts.key_features.map((f, n) => (n === i ? { ...f, ...patch } : f)) });
  const removeFeature = (i) => setFacts({ ...facts, key_features: facts.key_features.filter((_, n) => n !== i) });
  const addFeature = () =>
    setFacts({ ...facts, key_features: [...facts.key_features, { text: "", source: "seller", confirmed: true }] });

  // Nothing could be read from the photo: ask the seller to fill in the card by hand
  const photoEmpty = facts && images?.some((i) => i.kind === "original") &&
    FACT_FIELDS.filter(([, , type]) => type !== "seller").every(([k]) => !facts[k].value);
  const pending = facts
    ? FACT_FIELDS.filter(([k]) => facts[k].value && !facts[k].confirmed).length +
      facts.key_features.filter((f) => !f.confirmed).length
    : 0;

  const confirmed = confirmedCount(facts);
  const needs = platforms.filter((pl) => pl.facts_recommended);
  const hasSample = facts && (FACT_FIELDS.some(([k]) => facts[k]?.source === "sample"));

  return (
    <section>
      <div className="upload-block">
      <h2>Upload photos and fill in what you know</h2>
      <label>
        Product photos (1 to 5)
        <input type="file" accept="image/*" multiple
          onChange={(e) => setInput({ ...input, files: [...e.target.files].slice(0, 5) })} />
      </label>
      <div className="row">
        <label>Brand
          <input value={input.brand} onChange={(e) => setInput({ ...input, brand: e.target.value })} />
        </label>
        <label>Model
          <input value={input.model} onChange={(e) => setInput({ ...input, model: e.target.value })} />
        </label>
      </div>
      <label>
        Description (put specs such as size, weight and capacity here, for example: 40 oz capacity, 4 x 4 x 12 in, 1.2 lb)
        <textarea rows={3} value={input.description}
          onChange={(e) => setInput({ ...input, description: e.target.value })} />
      </label>
      <button onClick={() => onExtract(input)} disabled={busy}>Extract fact card</button>
      </div>

      {!facts && images?.length > 0 && (
        <div className="thumbs">
          {images.filter((i) => i.kind === "original").map((i) => (
            <figure key={i.id}>
              <img src={mediaUrl(i.url)} alt="product" />
              {i.meta?.synthetic_demo_photo && <figcaption>Demo photo</figcaption>}
            </figure>
          ))}
        </div>
      )}

      {facts && (
        <>
          <h2>Product fact card</h2>
          <p className="hint">
            Green = confirmed and used in copy. Yellow = read by the model or from your text: confirm it, or it will
            <strong> not</strong> be used. Red = please fill in. The copy only uses confirmed values on this card.
          </p>
          {hasSample && (
            <p className="hint">Demo mode: values tagged "Sample" belong to the built-in sample product. They were not
              read from your photo or text.</p>
          )}
          {photoEmpty && (
            <p className="issue soft">We couldn't read details from this photo. Please fill in the fields below.</p>
          )}
          <div className="toolbar">
            <button className="secondary small" onClick={confirmAll} disabled={!pending || photoEmpty}>
              Confirm all filled values ({pending})
            </button>
          </div>
          <div className="fact-layout">
            <aside className="fact-side">
            <nav className="fact-guide" aria-label="Fact card sections">
              <p className="guide-h">Fact card</p>
              {[...GROUPS.map(([id, name, keys]) => {
                const rows = keys.map((k) => factStatus(facts[k], FACT_FIELDS.find((f) => f[0] === k)[2]));
                const worst = rows.includes("red") ? "red" : rows.includes("yellow") ? "yellow" : rows.every((r) => r === "green") ? "green" : "";
                return [id, name, rows.filter((r) => r === "green").length, rows.length, worst];
              }), ["features", "Key features", facts.key_features.filter((f) => f.confirmed).length, facts.key_features.length,
                facts.key_features.some((f) => !f.confirmed) ? "yellow" : facts.key_features.length ? "green" : ""]
              ].map(([id, name, done, total, worst]) => (
                <a key={id} href="#/app" className={`guide-item${guide === id ? " on" : ""}`}
                  onClick={(e) => { e.preventDefault(); document.getElementById(`g-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" }); }}>
                  <span className="guide-arrow">{guide === id ? "↗" : ""}</span>
                  <span className="guide-name">{name}</span>
                  <span className={`guide-count ${worst}`}>{done}/{total}</span>
                </a>
              ))}
              <p className="guide-legend"><span><i className="dot green" />confirmed</span><span><i className="dot yellow" />to confirm</span><span><i className="dot red" />missing</span></p>
            </nav>
            {images?.some((i) => i.kind === "original") && (
              <div className="guide-photos">
                <p className="guide-h">Your photos</p>
                <div className="thumbs">
                  {images.filter((i) => i.kind === "original").map((i) => (
                    <figure key={i.id}>
                      <img src={mediaUrl(i.url)} alt="product" />
                      {i.meta?.synthetic_demo_photo && <figcaption>Demo photo</figcaption>}
                    </figure>
                  ))}
                </div>
              </div>
            )}
            </aside>
            <div className="fact-main">
              {GROUPS.map(([id, name, keys]) => (
                <div key={id} id={`g-${id}`} className="fact-group" data-guide={id}>
                  <p className="fact-group-h">{name}</p>
                  <div className="facts">
                    {FACT_FIELDS.filter(([k]) => keys.includes(k)).map(([key, label, type]) => {
                      const fact = facts[key];
                      const status = factStatus(fact, type);
                      return (
                        <div key={key} className={`fact ${status}`}>
                          <span className="fact-label"><Icon name={key} size={22} stroke={1.3} />{label}</span>
                          <input value={fact.value || ""} placeholder={type === "seller" ? "Please fill in" : ""}
                            onChange={(e) => updateFact(key, e.target.value)} />
                          {fact.source ? <span className="tag">{SOURCE_LABEL[fact.source]}</span> : <span />}
                          {status === "yellow" ? <button className="small" onClick={() => confirmFact(key)}>Confirm</button> : <span />}
                          {fact.note && <span className="fact-note">{fact.note}</span>}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
              <div id="g-features" className="fact-group" data-guide="features">
                <p className="fact-group-h">Key features</p>
                <p className="hint">Short facts about the product. Sizes, capacities and certifications belong in the fields above,
                  where they are checked.</p>
                <div className="facts">
                  {facts.key_features.map((f, i) => (
                    <div key={i} className={`fact feature ${f.confirmed ? "green" : "yellow"}`}>
                      <input value={f.text} onChange={(e) => setFeature(i, { text: e.target.value, source: "seller", confirmed: true })} />
                      {f.source ? <span className="tag">{SOURCE_LABEL[f.source]}</span> : <span />}
                      {f.confirmed ? <span /> : <button className="small" onClick={() => setFeature(i, { confirmed: true })}>Confirm</button>}
                      <button className="small secondary" onClick={() => removeFeature(i)} aria-label="Remove">✕</button>
                    </div>
                  ))}
                </div>
                <button className="secondary small" onClick={addFeature}>+ Add feature</button>
              </div>
            </div>
          </div>
          {problems?.length > 0 && problems.map((p) => <p key={p} className="issue hard">{p}</p>)}
          {pending > 0 && <p className="issue soft">{pending} value(s) are not confirmed and will not be used in the copy.</p>}
          {needs.length > 0 && (
            <p className={`issue ${needs.some((pl) => confirmed < pl.facts_recommended) ? "soft" : "ok"} completeness`}>
              {confirmed} confirmed fact{confirmed === 1 ? "" : "s"}. {needs.map((pl) =>
                `${pl.name} needs about ${pl.facts_recommended} to reach its word minimum without filler`).join("; ")}.
              {needs.some((pl) => confirmed < pl.facts_recommended)
                ? " More confirmed facts give more specific copy; you can still continue."
                : " Enough for every platform."}
            </p>
          )}
          <div>
            <button onClick={onSave} disabled={busy}>Save fact card and continue</button>
          </div>
        </>
      )}
    </section>
  );
}
