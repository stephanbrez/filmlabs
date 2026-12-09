// Scan resolution calculator (plan 2.3), ported from
// calculator_report() in src/filmlabs/derive.py; the Notion tables are
// pinned as Python tests in tests/unit/test_derive.py.
import { useMemo, useState } from "preact/hooks";
import { sizeClass, megapixels } from "../lib/derive";
import "./calculator.css";

// Standard print sizes in inches (plan 2.3).
const PRINT_SIZES: [number, number][] = [
  [4, 6],
  [5, 7],
  [8, 10],
  [11, 14],
  [16, 20],
  [20, 24],
  [24, 36],
];

function largestPrint(pixels: [number, number], dpi: number): [number, number] | null {
  const w = pixels[0] / dpi;
  const h = pixels[1] / dpi;
  const lo = Math.min(w, h);
  const hi = Math.max(w, h);
  let best: [number, number] | null = null;
  for (const size of PRINT_SIZES) {
    const short = Math.min(...size);
    const long = Math.max(...size);
    if (short <= lo + 0.1 && long <= hi + 0.1) best = size;
  }
  return best;
}

export default function Calculator() {
  const [fileSizeMb, setFileSizeMb] = useState("55");
  const [bitDepth, setBitDepth] = useState("");
  const [fileType, setFileType] = useState("jpeg");
  const [format, setFormat] = useState("35mm");

  const report = useMemo(() => {
    const size = Number(fileSizeMb);
    if (!Number.isFinite(size) || size <= 0) return null;
    const depth = bitDepth ? Number(bitDepth) : null;
    const mp = megapixels(null, size, depth, fileType);
    if (!mp) return null;
    const assumedDepth = depth ?? (fileType === "tiff" ? 48 : 24);
    const totalPx = (size * 8_000_000) / assumedDepth;
    const side = Math.floor(Math.sqrt(totalPx));
    const pixels: [number, number] = [side, side];
    return {
      mp: mp.mp,
      estimated: mp.estimated,
      pixels,
      sizeClass: sizeClass(mp.mp, format),
      print300: largestPrint(pixels, 300),
      print200: largestPrint(pixels, 200),
    };
  }, [fileSizeMb, bitDepth, fileType, format]);

  const fmtSize = (s: [number, number] | null) =>
    s ? `${s[0]}×${s[1]} in` : "smaller than 4×6";

  return (
    <div class="calc">
      <div class="calc-inputs">
        <label>
          File size (MB)
          <input type="number" min="0" step="0.1" value={fileSizeMb} onInput={(e) => setFileSizeMb((e.target as HTMLInputElement).value)} />
        </label>
        <label>
          Bit depth
          <select value={bitDepth} onChange={(e) => setBitDepth((e.target as HTMLSelectElement).value)}>
            <option value="">not known</option>
            <option value="16">16</option>
            <option value="24">24</option>
            <option value="32">32</option>
            <option value="48">48</option>
          </select>
        </label>
        <label>
          File type
          <select value={fileType} onChange={(e) => setFileType((e.target as HTMLSelectElement).value)}>
            <option value="jpeg">JPEG</option>
            <option value="tiff">TIFF</option>
            <option value="raw">RAW</option>
          </select>
        </label>
        <label>
          Film format
          <select value={format} onChange={(e) => setFormat((e.target as HTMLSelectElement).value)}>
            <option value="35mm">35mm</option>
            <option value="120">120</option>
          </select>
        </label>
      </div>
      <div class="calc-output" aria-live="polite">
        {!report ? (
          <p class="meta">Enter a file size to see the resolution.</p>
        ) : (
          <dl>
            <div>
              <dt>Pixels (approx.)</dt>
              <dd class="mono">
                {report.pixels[0]}×{report.pixels[1]}
                {report.estimated ? "*" : ""}
              </dd>
            </div>
            <div>
              <dt>Megapixels</dt>
              <dd class="mono">{report.mp.toFixed(1)} MP</dd>
            </div>
            <div>
              <dt>Size class ({format})</dt>
              <dd class="mono">{report.sizeClass ?? "—"}</dd>
            </div>
            <div>
              <dt>Largest print at 300 DPI</dt>
              <dd class="mono">{fmtSize(report.print300)}</dd>
            </div>
            <div>
              <dt>Largest print at 200 DPI</dt>
              <dd class="mono">{fmtSize(report.print200)}</dd>
            </div>
          </dl>
        )}
        {report?.estimated ? <p class="meta">* estimated from file size and assumed bit depth</p> : null}
      </div>
    </div>
  );
}
