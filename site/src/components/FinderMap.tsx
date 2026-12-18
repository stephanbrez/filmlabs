// Lab finder map (plan 4.3): MapLibre with price-label markers.
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import * as maplibregl from "maplibre-gl";
import type { Map as MLMap } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { City, Lab } from "../lib/types";
import { priceText } from "../lib/format";
import { hasWebGL } from "../lib/webgl";

export interface MarkerLab {
  slug: string;
  name: string;
  lat: number;
  lng: number;
  total: number | null;
  kind: "exact" | "from";
  specialty: boolean;
  /** Full-detail-via-specialty flag: total is the per-frame price. */
  perFrame?: boolean;
  area: string;
}

export function labsWithCoords(labs: Lab[]): Lab[] {
  return labs.filter((l) => l.locations.some((loc) => loc.lat != null && loc.lng != null));
}

interface Props {
  city: City;
  markers: MarkerLab[];
  locale: string;
  currency: string;
  selected: string | null;
  onSelect: (slug: string) => void;
  /** Legend note, e.g. what the tones mean for the current job. */
  legendNote?: string;
}

export default function FinderMap({ city, markers, locale, currency, selected, onSelect, legendNote }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const markerRefs = useRef<maplibregl.Marker[]>([]);
  const [ready, setReady] = useState(false);
  // SSR renders the normal container; WebGL is checked in the mount
  // effect — a hydration-time branch would leave stale SSR markup.
  const [supported, setSupported] = useState(true);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  const tone = useMemo(() => {
    const totals = markers.map((m) => m.total).filter((t): t is number => t != null);
    if (totals.length < 3) return () => "low";
    const sorted = [...totals].sort((a, b) => a - b);
    const third = (v: number) =>
      v <= sorted[Math.floor((sorted.length - 1) / 3)] ? "low" : v <= sorted[Math.floor((2 * (sorted.length - 1)) / 3)] ? "mid" : "high";
    return third;
  }, [markers]);

  useEffect(() => {
    if (!container.current || mapRef.current) return;
    if (!hasWebGL()) {
      setSupported(false);
      return;
    }
    const map = new maplibregl.Map({
      container: container.current,
      style: "https://tiles.openfreemap.org/styles/positron",
      // city.yaml stores center as [lat, lng]; MapLibre takes [lng, lat].
      center: [city.map.center[1], city.map.center[0]],
      zoom: city.map.zoom,
      attributionControl: false,
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.on("load", () => setReady(true));
    (window as never as Record<string, unknown>).__mlMap = map;
    mapRef.current = map;
  }, [city]);

  // Rebuild markers when the marker set or selection changes.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !supported) return;
    for (const marker of markerRefs.current) marker.remove();
    markerRefs.current = [];
    for (const m of markers) {
      const el = document.createElement("button");
      el.type = "button";
      el.className = `map-marker ${m.perFrame ? "tone-flag" : m.total == null ? "tone-mid" : `tone-${tone(m.total)}`}${m.specialty ? " specialty" : ""}${selected === m.slug ? " selected" : ""}`;
      el.setAttribute(
        "aria-label",
        `${m.name}, ${m.area}, ${m.total == null ? "price unknown" : `${priceText(m.total, m.kind, locale, currency)}${m.perFrame ? " per frame" : ""}`}`,
      );
      el.textContent = `${m.specialty ? "◆ " : ""}${m.total == null ? "—" : priceText(m.total, m.kind, locale, currency)}${m.perFrame ? "/frame" : ""}`;
      el.addEventListener("click", () => onSelectRef.current(m.slug));
      const marker = new maplibregl.Marker({ element: el, anchor: "bottom" })
        .setLngLat([m.lng, m.lat])
        .addTo(map);
      markerRefs.current.push(marker);
    }
  }, [markers, selected, tone, locale, currency, ready]);

  useEffect(() => () => mapRef.current?.remove(), []);

  if (!supported) {
    return (
      <div class="map-frame">
        <div class="map-fallback">
          <p>The map needs WebGL, which this browser has turned off.</p>
          <p class="meta">The list and table still show every lab with prices.</p>
        </div>
      </div>
    );
  }

  return (
    <div class="map-frame">
      <div class="map-holder" ref={container} />
      <div class="map-legend" aria-hidden="true">
        <span class="legend-item"><span class="legend-swatch tone-low" /> lowest third</span>
        <span class="legend-item"><span class="legend-swatch tone-mid" /> middle</span>
        <span class="legend-item"><span class="legend-swatch tone-high" /> highest</span>
        <span class="legend-item">◆ specialty scanning</span>
        {markers.some((m) => m.perFrame) ? (
          <span class="legend-item">
            <span class="legend-swatch tone-flag" /> full detail via specialty scan, per frame
          </span>
        ) : null}
        {markers.some((m) => m.total == null) ? (
          <span class="legend-item">— size not published</span>
        ) : null}
        {legendNote && <span class="legend-note">{legendNote}</span>}
      </div>
    </div>
  );
}
