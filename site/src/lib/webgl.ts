/** True when the browser can render a MapLibre canvas (WebGL present).
    Hardened browsers (LibreWolf, Tor) ship WebGL off; show a fallback. */
export function hasWebGL(): boolean {
  if (typeof document === "undefined") return true; // SSR: assume yes
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext("webgl") || canvas.getContext("experimental-webgl"));
  } catch {
    return false;
  }
}
