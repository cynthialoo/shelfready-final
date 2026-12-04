import { useState } from "react";
import * as api from "./api.js";
import Icon from "./icons.jsx";

const EMPTY_FIELD = { key: "", label: "", kind: "text", required: false, level: "hard" };
const NUM_KEYS = ["max_chars", "min_chars", "min_words", "target_count", "min_count", "max_count", "max_chars_each"];

// Form for a seller-defined platform. It saves the same profile format as the built-in YAML files.
function CustomPlatformForm({ platforms, onSaved, onCancel, initial }) {
  const [p, setP] = useState(initial || {
    id: "", name: "", tone: "", banned_words: [], fields: [{ ...EMPTY_FIELD, key: "title", label: "Title", required: true, max_chars: 80 }],
    main_image: { background: "#FFFFFF", min_long_edge: 1000, target_fill_ratio: 0.85 },
  });
  const [error, setError] = useState("");

  const copyFrom = async (id) => {
    if (!id) return;
    const src = await api.getPlatform(id);
    setP({ ...src, id: `${id}_copy`, name: `${src.name} (my copy)`, custom: true });
  };
  const setField = (i, patch) => setP({ ...p, fields: p.fields.map((f, n) => (n === i ? { ...f, ...patch } : f)) });
  const numberOrNull = (v) => (v === "" ? null : Number(v));

  const save = async () => {
    setError("");
    const clean = {
      ...p,
      banned_words: (typeof p.banned_words === "string" ? p.banned_words.split(",") : p.banned_words)
        .map((w) => w.trim()).filter(Boolean),
      fields: p.fields.filter((f) => f.key).map((f) => {
        const out = {};
        Object.entries(f).forEach(([k, v]) => { if (v !== null && v !== "" && v !== undefined) out[k] = v; });
        if (out.kind === "text") NUM_KEYS.slice(3).forEach((k) => delete out[k]);
        return out;
      }),
    };
    delete clean.custom;
    try {
      await api.saveCustomPlatform(clean);
      onSaved(clean.id);
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <div className="panel">
      <h3>{initial ? "Edit" : "New"} custom platform</h3>
      <label>Start from a copy of
        <select onChange={(e) => copyFrom(e.target.value)} defaultValue="">
          <option value="">(blank)</option>
          {platforms.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      </label>
      <div className="row">
        <label>Id (lowercase, no spaces)<input value={p.id} onChange={(e) => setP({ ...p, id: e.target.value })} /></label>
        <label>Name<input value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></label>
      </div>
      <label>Tone (for the writer; not checked)<input value={p.tone} onChange={(e) => setP({ ...p, tone: e.target.value })} /></label>
      <label>Banned words (comma separated)
        <input value={Array.isArray(p.banned_words) ? p.banned_words.join(", ") : p.banned_words}
          onChange={(e) => setP({ ...p, banned_words: e.target.value })} />
      </label>
      <div className="row">
        <label>Main image background<input value={p.main_image.background || ""}
          onChange={(e) => setP({ ...p, main_image: { ...p.main_image, background: e.target.value } })} /></label>
        <label>Main image min long edge (px)<input type="number" value={p.main_image.min_long_edge || ""}
          onChange={(e) => setP({ ...p, main_image: { ...p.main_image, min_long_edge: numberOrNull(e.target.value) } })} /></label>
      </div>
      <h4>Fields</h4>
      <div className="field-table">
        <div className="field-row head">
          <span>key</span><span>label</span><span>type</span><span>required</span><span>level</span>
          <span>max chars</span><span>min words</span><span>items (min/target/max)</span><span>max chars each</span><span />
        </div>
        {p.fields.map((f, i) => (
          <div className="field-row" key={i}>
            <input value={f.key} onChange={(e) => setField(i, { key: e.target.value })} />
            <input value={f.label} onChange={(e) => setField(i, { label: e.target.value })} />
            <select value={f.kind || (f.count ? "list" : "text")} onChange={(e) => setField(i, { kind: e.target.value })}>
              <option value="text">text</option><option value="list">list</option>
            </select>
            <input type="checkbox" checked={!!f.required} onChange={(e) => setField(i, { required: e.target.checked })} />
            <select value={f.level} onChange={(e) => setField(i, { level: e.target.value })}>
              <option value="hard">hard</option><option value="soft">soft</option>
            </select>
            <input type="number" value={f.max_chars ?? ""} onChange={(e) => setField(i, { max_chars: numberOrNull(e.target.value) })} />
            <input type="number" value={f.min_words ?? ""} onChange={(e) => setField(i, { min_words: numberOrNull(e.target.value) })} />
            <span className="triple">
              {["min_count", "target_count", "max_count"].map((k) => (
                <input key={k} type="number" disabled={(f.kind || (f.count ? "list" : "text")) !== "list"} value={f[k] ?? ""}
                  onChange={(e) => setField(i, { [k]: numberOrNull(e.target.value) })} />
              ))}
            </span>
            <input type="number" disabled={(f.kind || (f.count ? "list" : "text")) !== "list"} value={f.max_chars_each ?? ""}
              onChange={(e) => setField(i, { max_chars_each: numberOrNull(e.target.value) })} />
            <button className="small secondary" onClick={() => setP({ ...p, fields: p.fields.filter((_, n) => n !== i) })}>✕</button>
          </div>
        ))}
      </div>
      <button className="secondary small" onClick={() => setP({ ...p, fields: [...p.fields, { ...EMPTY_FIELD }] })}>+ Add field</button>
      {error && <p className="error">{error}</p>}
      <div>
        <button onClick={save}>Save platform</button>
        <button className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

export default function PlatformStep({ platforms, selected, setSelected, busy, onBack, onGenerate, reloadPlatforms }) {
  const [editing, setEditing] = useState(null);   // null | "new" | profile
  const [withImages, setWithImages] = useState(true);

  const edit = async (id) => setEditing(await api.getPlatform(id));
  const remove = async (id) => {
    await api.deleteCustomPlatform(id);
    setSelected(selected.filter((x) => x !== id));
    reloadPlatforms();
  };

  return (
    <section>
      <h2>Choose where to list</h2>
      <p className="hint">Pick one or more platforms. Each platform's rules come from its rule profile.</p>
      <div className="cards">
        {platforms.map((p) => {
          const on = selected.includes(p.id);
          return (
            <div key={p.id} className={`card ${on ? "on" : ""}`}>
              <button role="checkbox" aria-checked={on} className="card-hit"
                onClick={() => setSelected(on ? selected.filter((x) => x !== p.id) : [...selected, p.id])}>
                <span className="pc-top"><span className={`pc-tick${on ? " on" : ""}`}>{on ? "✓" : ""}</span></span>
                <strong>{p.name}</strong>
                <span className="pc-kind">{p.custom ? "Custom platform" : "Marketplace"}</span>
                <span className="pc-rules">{p.hints.map((h) => <span key={h} className="pc-hint"><Icon name="check" size={14} stroke={2} />{h}</span>)}</span>
              </button>
              {p.custom && p.id !== "custom_shop" && (
                <span className="card-actions">
                  <button className="small secondary" onClick={() => edit(p.id)}>Edit</button>
                  <button className="small secondary" onClick={() => remove(p.id)}>Delete</button>
                </span>
              )}
            </div>
          );
        })}
      </div>
      {editing ? (
        <CustomPlatformForm platforms={platforms} initial={editing === "new" ? null : editing}
          onCancel={() => setEditing(null)}
          onSaved={(id) => { setEditing(null); reloadPlatforms(); setSelected([...new Set([...selected, id])]); }} />
      ) : (
        <button className="secondary small" onClick={() => setEditing("new")}>+ Add a custom platform</button>
      )}
      <label className="inline">
        <input type="checkbox" checked={withImages} onChange={(e) => setWithImages(e.target.checked)} />
        Also make a main image for each platform
      </label>
      <div>
        <button className="secondary" onClick={onBack}>Back</button>
        <button onClick={() => onGenerate(withImages)} disabled={busy || selected.length === 0}>Generate</button>
      </div>
    </section>
  );
}
