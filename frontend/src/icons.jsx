// Thin line icons (24 x 24, stroke = currentColor), used on the intro page and next to fact card fields.

const P = {
  // fact card fields
  product_name: "M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9-9-9z M7.5 6v.01",
  brand: "M12 15a6 6 0 1 0 0-12 6 6 0 0 0 0 12z M8.6 13.9 7 21l5-2.6 5 2.6-1.6-7.1 M12 6.5l1 2 2.2.3-1.6 1.5.4 2.2-2-1-2 1 .4-2.2-1.6-1.5 2.2-.3z",
  model: "M4 5v14 M7 5v14 M9.5 5v14 M13 5v14 M15.5 5v14 M18 5v14 M20.5 5v14",
  color: "M12 3c3 4 6.5 7.6 6.5 11.2a6.5 6.5 0 0 1-13 0C5.5 10.6 9 7 12 3z M9 14.5a3 3 0 0 0 3 3",
  material: "M12 3 3 7.8l9 4.8 9-4.8L12 3z M3 12.2l9 4.8 9-4.8 M3 16.6l9 4.8 9-4.8",
  shape: "M12 3 4 7.5v9L12 21l8-4.5v-9L12 3z M4 7.5 12 12l8-4.5 M12 12v9",
  pattern: "M4 4h16v16H4z M4 9.3h16 M4 14.7h16 M9.3 4v16 M14.7 4v16",
  category: "M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4",
  target_audience: "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6 M17 11.5a2.5 2.5 0 1 0 0-5 M17.5 14.3c2 .6 3.5 2.6 3.5 5.7",
  use_scenarios: "M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z M12 12.3a2.3 2.3 0 1 0 0-4.6 2.3 2.3 0 0 0 0 4.6z",
  dimensions: "M3 16.5 16.5 3 21 7.5 7.5 21z M7 12.5l2 2 M10 9.5l2 2 M13 6.5l2 2",
  weight: "M9 10V8a3 3 0 0 1 6 0v2 M6.6 10h10.8l1.6 9.8a1 1 0 0 1-1 1.2H6a1 1 0 0 1-1-1.2z",
  capacity: "M7 3h10 M8.5 3v6L4.2 18.7A1.6 1.6 0 0 0 5.6 21h12.8a1.6 1.6 0 0 0 1.4-2.3L15.5 9V3 M6.3 15h11.4",
  origin: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 3c2.5 2.5 3.8 5.6 3.8 9s-1.3 6.5-3.8 9c-2.5-2.5-3.8-5.6-3.8-9S9.5 5.5 12 3z M3 12h18",
  // intro page
  camera: "M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z M12 17a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z",
  card: "M3 6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M7 9h6 M7 13h4 M14 15l2 2 4-4",
  rules: "M9 6h11 M9 12h11 M9 18h11 M4.5 6h.01 M4.5 12h.01 M4.5 18h.01",
  store: "M4.5 10.5V20h15v-9.5 M3 9.5 5 4h14l2 5.5c0 1.4-1.3 2.5-3 2.5s-3-1.1-3-2.5c0 1.4-1.3 2.5-3 2.5s-3-1.1-3-2.5c0 1.4-1.3 2.5-3 2.5s-3-1.1-3-2.5z M10 20v-5h4v5",
  write: "M4 20h4L19 9a2.1 2.1 0 0 0-3-3L5 17v3z M14 7l3 3",
  shield: "M12 3 4.5 6v6c0 4.5 3.2 7.8 7.5 9 4.3-1.2 7.5-4.5 7.5-9V6L12 3z M8.5 12l2.5 2.5 4.5-5",
  repair: "M14.7 6.3a4 4 0 0 0-5.4 5.2L3.5 17.3a1.8 1.8 0 0 0 2.5 2.5l5.8-5.8a4 4 0 0 0 5.2-5.4l-2.6 2.6-2.3-.4-.4-2.3z",
  image: "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z M9 10.8a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6z M21 16l-5-5L5 21",
  scene: "M3 20 9 11l4 5 3-3 5 7z M17 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  shopper: "M3 4h2l2.4 11.2a1.5 1.5 0 0 0 1.5 1.2h8.4a1.5 1.5 0 0 0 1.5-1.1L20.5 8H6.2 M9.5 21a1.2 1.2 0 1 0 0-2.4 1.2 1.2 0 0 0 0 2.4z M17 21a1.2 1.2 0 1 0 0-2.4 1.2 1.2 0 0 0 0 2.4z",
  unique: "M12 3v4 M12 17v4 M3 12h4 M17 12h4 M6 6l2.5 2.5 M15.5 15.5 18 18 M6 18l2.5-2.5 M15.5 8.5 18 6",
  export: "M12 3v12 M7.5 10.5 12 15l4.5-4.5 M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
  layers: "M12 3 3 7.8l9 4.8 9-4.8L12 3z M3 12.2l9 4.8 9-4.8",
  history: "M3 12a9 9 0 1 0 3-6.7 M3 4v4h4 M12 7v5l3 2",
  arrow: "M5 12h14 M13 6l6 6-6 6",
  save: "M5 3h11l4 4v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a1 1 0 0 1 1-2z M8 3v5h7V3 M8 21v-6h8v6",
  refresh: "M20 11a8 8 0 0 0-14.5-4.5L4 8 M4 4v4h4 M4 13a8 8 0 0 0 14.5 4.5L20 16 M20 20v-4h-4",
  undo: "M9 14 4 9l5-5 M4 9h10.5a5.5 5.5 0 0 1 0 11H11",
  check: "M5 12.5l4.5 4.5L19 7.5",
  keep: "M4 5h16v14H4z M8 12l2.5 2.5L16 9",
  logo: "M4 7h16 M4 7v12h16V7 M4 7l2-3h12l2 3 M9 11h6",
};

export default function Icon({ name, size = 24, className = "", stroke = 1.5 }) {
  const d = P[name];
  if (!d) return null;
  return (
    <svg className={`icon ${className}`} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}
