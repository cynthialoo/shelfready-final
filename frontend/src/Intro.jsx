// Product introduction page. Pure presentation: it only links to the app (#/app); no product logic lives here.
import Icon from "./icons.jsx";

// The fanned strip: k = position from the centre (negative = left). Each card names one real feature.
const LEFT = [
  { icon: "camera", title: "Read from photos", text: "A vision model reads colour, material and shape", tone: "amber" },
  { icon: "card", title: "Confirm the facts", text: "Nothing is used until you confirm it", tone: "sage" },
  { icon: "rules", title: "Platform rules", text: "Amazon, Walmart and your own store", tone: "ink" },
  { icon: "write", title: "Copy per platform", text: "Title, bullets, description, search terms", tone: "sky" },
  { icon: "shield", title: "Fact check", text: "Numbers, colours, materials", tone: "clay" },
];
const RIGHT = [
  { icon: "repair", title: "Auto-repair", text: "Fixes only the failing fields", tone: "olive" },
  { icon: "image", title: "Main image", text: "Background, fill ratio and size", tone: "paper" },
  { icon: "scene", title: "Scene images", text: "Your real product, new background", tone: "dusk" },
  { icon: "shopper", title: "AI shopper", text: "Experimental: would a shopper pick it?", tone: "plum" },
  { icon: "export", title: "Export", text: "Text, CSV, ZIP, HTML, JSON‑LD", tone: "amber" },
];

const STEPS = [
  ["Product", "Upload 1–5 photos and type what you know: sizes, weight and capacity come only from your text."],
  ["Platforms", "Pick Amazon, Walmart or your own store. Each one brings its own rule profile."],
  ["Generate & edit", "Copy is written from confirmed facts only. Edit, keep the lines you like, rewrite the rest."],
  ["Check & export", "Every field is checked before export. Listings with must-fix problems leave as drafts."],
];

const CHECKS = [
  ["rules", "Platform rules", "Lengths · counts · banned phrases · capitalization", "Rule profile"],
  ["card", "Facts", "Numbers with unit conversion · colours · materials · certifications", "Confirmed fact card"],
  ["layers", "Consistency", "The same facts on every platform", "Cross-platform"],
  ["repair", "Auto-repair", "≤ 3 attempts · failing fields only", "Stops when no progress"],
  ["image", "Main image", "Background · fill ratio · size", "Platform spec"],
  ["scene", "Scene images", "Original product pasted back · fidelity checked", "DINOv2 / CLIP · ΔE00 · OCR"],
  ["shopper", "AI shopper", "Top-3 among 10 similar products · experimental", "Held-out model"],
  ["export", "Export", "Text · CSV · ZIP · HTML · JSON‑LD", "Versioned · drafts marked"],
];

function FanCard({ item, k }) {
  return (
    <div className={`fan-card tone-${item.tone} fan-a${Math.abs(k)}`} style={{ "--k": k, "--a": Math.abs(k) }}>
      <Icon name={item.icon} size={34} stroke={1.3} />
      <div className="fan-text"><strong>{item.title}</strong><span>{item.text}</span></div>
    </div>
  );
}

function StartBar({ label = "Start with a product photo" }) {
  return (
    <a className="start-bar" href="#/app">
      <Icon name="camera" size={22} stroke={1.4} />
      <span>{label}</span>
      <span className="start-go"><Icon name="arrow" size={18} stroke={1.8} /></span>
    </a>
  );
}

export default function Intro({ health }) {
  return (
    <div className="intro">
      <nav className="i-nav">
        <a className="i-logo" href="#/"><Icon name="logo" size={20} stroke={1.6} /> ShelfReady</a>
        <div className="i-nav-right">
          <a className="i-soft" href="#how">How it works</a>
          <a className="i-cta" href="#/app">Open ShelfReady</a>
        </div>
      </nav>

      <div className="i-hero">
        <p className="i-title">One product photo.<br />Every shelf, ready.</p>
        <div className="fan" aria-hidden="true">
          {LEFT.map((it, i) => <FanCard key={it.title} item={it} k={i - LEFT.length} />)}
          <div className="fan-card fan-center" style={{ "--k": 0, "--a": 0 }}>
            <img src="/intro/hero-lamp.jpg" alt="" />{/* photo: George Bakos on Unsplash (Unsplash License) */}
            <div className="fan-listing">
              <span className="l-plat">Amazon · Walmart · Your store</span>
              <span className="l-line w90" /><span className="l-line w70" /><span className="l-line w80" />
              <span className="l-ok"><i /> Checked against the fact card</span>
            </div>
          </div>
          {RIGHT.map((it, i) => <FanCard key={it.title} item={it} k={i + 1} />)}
        </div>
        <p className="i-sub">
          Upload photos, confirm a product fact card, and get listing copy and images for Amazon, Walmart and your own
          store, checked against each platform's rules and against the facts you confirmed before anything is exported.
        </p>
        <StartBar />
        <p className="i-note">
          {health?.mode === "demo" ? "Demo mode: sample data, no model or API key needed." : "Runs on local models."}
        </p>
      </div>

      <div className="i-block" id="how">
        <p className="i-h">How it works</p>
        <ol className="i-steps">
          {STEPS.map(([t, d], i) => (
            <li key={t}><span className="i-num">0{i + 1}</span><strong>{t}</strong><span>{d}</span></li>
          ))}
        </ol>
      </div>

      <div className="i-block i-spec">
        <p className="i-h">What every listing is checked against</p>
        <div className="spec">
          {CHECKS.map(([icon, name, value, unit]) => (
            <div className="spec-row" key={name}>
              <Icon name={icon} size={40} stroke={1.1} />
              <span className="spec-name">{name}</span>
              <span className="spec-value">{value}</span>
              <span className="spec-unit">{unit}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="i-foot">
        <p className="i-title small">Ready when you are.</p>
        <StartBar label="Open the four-step wizard" />
        <p className="i-note">Nothing the model reads is used until you confirm it. Everything is saved: edits, versions, images and reports.</p>
      </div>
    </div>
  );
}
