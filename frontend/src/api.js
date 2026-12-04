// All communication with the backend lives in this file.
// In development (npm run dev) requests go to /api and Vite forwards them to the backend.
// After the build, the web page and the API share one address, so requests go directly.
export const BASE = import.meta.env.DEV ? "/api" : "";

async function request(path, options) {
  const resp = await fetch(BASE + path, options);
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join("; ") : body.detail;
    throw new Error(detail || `Request failed (${resp.status})`);
  }
  return resp;
}

const json = (method, data) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});
const get = (path) => request(path).then((r) => r.json());
const send = (method, path, data) => request(path, json(method, data)).then((r) => r.json());

export const getHealth = () => get("/health");
export const getPlatforms = () => get("/platforms");
export const getPlatform = (id) => get(`/platforms/${id}`);
export const saveCustomPlatform = (profile) => send("POST", "/platforms/custom", profile);
export const deleteCustomPlatform = (id) => request(`/platforms/custom/${id}`, { method: "DELETE" }).then((r) => r.json());

export function createProduct({ files, description, brand, model }) {
  const form = new FormData();
  files.forEach((f) => form.append("images", f));
  form.append("description", description);
  form.append("brand", brand);
  form.append("model", model);
  return request("/products", { method: "POST", body: form }).then((r) => r.json());
}

export const getProduct = (id) => get(`/products/${id}`);
export const listProducts = () => get("/products");
export const saveFacts = (id, facts) => send("PUT", `/products/${id}/facts`, facts);

// regenerate = true asks the backend for a new version instead of the cached one
export const generateListing = (product_id, platforms, regenerate = false) =>
  send("POST", "/listing", { product_id, platforms, regenerate });
export const saveListing = (id, platform, fields, source = "edit", note = "") =>
  send("PUT", `/listings/${id}/${platform}`, { fields, source, note });
export const regenerateUnapproved = (id, platform, keep) =>
  send("POST", `/listings/${id}/${platform}/regenerate-unapproved`, { keep });
export const listingHistory = (id, platform) => get(`/listings/${id}/${platform}/history`);
export const restoreVersion = (id, platform, version) =>
  send("POST", `/listings/${id}/${platform}/restore/${version}`, {});
export const repair = (product_id, platform, include_soft = false, keep = null) =>
  send("POST", "/repair", { product_id, platform, include_soft, keep });
export const checkConsistency = (product_id) => send("POST", "/check/consistency", { product_id });

export const makeMainImages = (product_id, platforms) => send("POST", "/main-image", { product_id, platforms });
export const startScenes = (product_id, methods, count) =>
  send("POST", "/scene-image", { product_id, methods, count });
export const getJob = (id) => get(`/jobs/${id}`);
export const startOptimize = (product_id, platform, mode, split, quick = true) =>
  send("POST", "/optimize", { product_id, platform, mode, split, quick, background: true });

// Poll a background job until it finishes.
export async function waitJob(id, onTick, intervalMs = 1500) {
  for (;;) {
    const job = await getJob(id);
    onTick && onTick(job);
    if (["done", "failed", "timeout"].includes(job.status)) {
      if (job.status !== "done") throw new Error(job.error?.split("\n")[0] || job.status);
      return job.result;
    }
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

export const exportText = (id, format = "text") => request(`/export/${id}?format=${format}`).then((r) => r.text());
export const exportJsonLd = (id, platform) => get(`/export/${id}?format=jsonld${platform ? `&platform=${platform}` : ""}`);
export const exportUrl = (id, format) => `${BASE}/export/${id}?format=${format}`;
export const mediaUrl = (url) => BASE + url;
