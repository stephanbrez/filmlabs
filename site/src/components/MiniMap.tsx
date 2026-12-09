// Mini map for the lab page (plan 4.4): film-framed map with a label
// marker per location.
import { useEffect, useRef, useState } from "preact/hooks";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { hasWebGL } from "../lib/webgl";

interface Marker {
  lat: number;
  lng: number;
  label: string;
}

export default function MiniMap({ markers }: { markers: Marker[] }) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markerRefs = useRef<maplibregl.Marker[]>([]);
  const [ready, setReady] = useState(false);
  // SSR renders the normal container; WebGL is checked in the mount
  // effect (see FinderMap).
  const [supported, setSupported] = useState(true);

  useEffect(() => {
    if (!container.current || mapRef.current) return;
    if (!hasWebGL()) {
      setSupported(false);
      return;
    }
    const map = new maplibregl.Map({
      container: container.current,
      style: "https://tiles.openfreemap.org/styles/positron",
      center: [markers[0].lng, markers[0].lat], // [lng, lat]
      zoom: 14,
      attributionControl: false,
      interactive: false,
      scrollZoom: false,
    });
    map.on("load", () => setReady(true));
    mapRef.current = map;
  }, [markers]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    for (const m of markerRefs.current) m.remove();
    markerRefs.current = [];
    const bounds = new maplibregl.LngLatBounds();
    for (const m of markers) {
      const el = document.createElement("div");
      el.className = "map-marker tone-low";
      el.textContent = m.label;
      // MapLibre gives the marker aria-label "Map marker"; axe flags text
      // that the accessible name doesn't include, so name it from the label.
      el.setAttribute("aria-label", m.label);
      markerRefs.current.push(
        new maplibregl.Marker({ element: el, anchor: "bottom" }).setLngLat([m.lng, m.lat]).addTo(map),
      );
      bounds.extend([m.lng, m.lat]);
    }
    if (markers.length > 1) map.fitBounds(bounds, { padding: 60, maxZoom: 15 });
  }, [markers, ready]);

  useEffect(() => () => mapRef.current?.remove(), []);

  if (!supported) {
    return (
      <div class="mini-map-frame">
        <div class="map-fallback mini-map-holder">
          <p>The map needs WebGL, which this browser has turned off.</p>
          <p class="meta">The address is listed above.</p>
        </div>
      </div>
    );
  }

  return (
    <div class="mini-map-frame">
      <div ref={container} class="mini-map-holder" />
    </div>
  );
}
