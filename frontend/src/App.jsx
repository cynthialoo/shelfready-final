import { useEffect, useState } from "react";
import * as api from "./api.js";
import EditStep from "./EditStep.jsx";
import Intro from "./Intro.jsx";
import ExportStep from "./ExportStep.jsx";
import PlatformStep from "./PlatformStep.jsx";
import ProductStep from "./ProductStep.jsx";

const STEPS = ["Product", "Platforms", "Generate & edit", "Check & export"];

// "#/app" opens the wizard; anything else shows the product introduction page.
const isApp = () => window.location.hash.startsWith("#/app");

export default function App() {
  const [view, setView] = useState(isApp() ? "app" : "intro");
  useEffect(() => {
    const onHash = () => {
      const next = isApp() ? "app" : window.location.hash === "#/" || !window.location.hash ? "intro" : null;
      if (next) { setView(next); window.scrollTo(0, 0); }
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [step, setStep] = useState(0);
  const [health, setHealth] = useState(null);
  const [platforms, setPlatforms] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const [saved, setSaved] = useState([]);
  const [productId, setProductId] = useState(null);
  const [facts, setFacts] = useState(null);
  const [problems, setProblems] = useState([]);
  const [images, setImages] = useState([]);
  const [selected, setSelected] = useState([]);
  const [listings, setListings] = useState({});

  const reloadPlatforms = () => api.getPlatforms().then(setPlatforms).catch((e) => setError(e.message));
  useEffect(() => {
    api.getHealth().then(setHealth).catch((e) => setError(e.message));
    reloadPlatforms();
    api.listProducts().then(setSaved).catch(() => {});
  }, []);

  // Wrapper: shows the busy state and handles errors in one place
  async function run(fn) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const reloadProduct = async (id = productId) => {
    const p = await api.getProduct(id);
    setFacts(p.facts);
    setProblems(p.problems);
    setImages(p.images);
    setListings(p.listings);
    return p;
  };

  const extract = (input) => run(async () => {
    const res = await api.createProduct(input);
    setProductId(res.product_id);
    setFacts(res.facts);
    setProblems(res.problems);
    setImages(res.images);
    setListings({});
  });

  const openSaved = (id) => run(async () => {
    setProductId(id);
    const p = await reloadProduct(id);
    setSelected(Object.keys(p.listings));
    setStep(Object.keys(p.listings).length ? 2 : 0);
  });

  const saveFacts = () => run(async () => {
    const res = await api.saveFacts(productId, {
      ...facts, key_features: facts.key_features.filter((f) => f.text.trim()),
    });
    setFacts(res.facts);
    setProblems(res.problems);
    if (res.problems.length) throw new Error(res.problems.join(" "));
    if (res.stale_listings.length) await reloadProduct();
    setStep(1);
  });

  const generate = (withImages) => run(async () => {
    const res = await api.generateListing(productId, selected);
    if (withImages && images.some((i) => i.kind === "original")) await api.makeMainImages(productId, selected);
    await reloadProduct();
    setListings((l) => ({ ...l, ...res }));
    setStep(2);
  });

  if (view === "intro") return <Intro health={health} />;

  return (
    <div className="page">
      <header>
        <h1>ShelfReady</h1>
        {health && (
          <>
            <span className={`badge mode-${health.mode}`}>{health.mode === "demo" ? "Demo mode (sample data)" : "Local models"}</span>
            <span className="badge">Images: {health.image_backend === "diffusers" ? "Stable Diffusion" : "demo placeholders"}</span>
          </>
        )}
        <a className="badge about" href="#/">About ShelfReady</a>
      </header>

      <ol className="steps">
        {STEPS.map((name, i) => (
          <li key={name} className={i === step ? "current" : i < step ? "done" : ""}>
            <button className="step-link" disabled={!productId || (i >= 2 && !Object.keys(listings).length)} onClick={() => setStep(i)}>
              {i + 1}. {name}
            </button>
          </li>
        ))}
      </ol>

      {error && <p className="error">Something went wrong: {error}</p>}
      {busy && <p className="busy">Working, please wait…</p>}

      {step === 0 && saved.length > 0 && !productId && (
        <section className="saved">
          <h2>Continue a saved product</h2>
          <div className="toolbar">
            {saved.slice(0, 8).map((p) => (
              <button key={p.id} className="small secondary" onClick={() => openSaved(p.id)}>{p.name || p.id}</button>
            ))}
          </div>
        </section>
      )}

      {step === 0 && (
        <ProductStep busy={busy} onExtract={extract} facts={facts} setFacts={setFacts} problems={problems}
          onSave={saveFacts} images={images} mediaUrl={api.mediaUrl} platforms={platforms} />
      )}
      {step === 1 && (
        <PlatformStep platforms={platforms} selected={selected} setSelected={setSelected} busy={busy}
          onBack={() => setStep(0)} onGenerate={generate} reloadPlatforms={reloadPlatforms} />
      )}
      {step === 2 && Object.keys(listings).length > 0 && (
        <EditStep productId={productId} platforms={platforms} listings={listings} setListings={setListings}
          mode={health?.mode} health={health} busy={busy} run={run} images={images}
          reloadProduct={() => reloadProduct()} onBack={() => setStep(1)} onNext={() => setStep(3)} />
      )}
      {step === 3 && (
        <ExportStep productId={productId} platforms={platforms} listings={listings} setListings={setListings}
          images={images} busy={busy} run={run} onBack={() => setStep(2)} />
      )}
    </div>
  );
}
