// Scan guide calculator (plan 2.3), built on calculatorReport() in
// ../lib/derive — the same functions that classify lab scans, so the
// guide and the site cannot disagree. The Python reference pins the
// behaviour in tests/unit/test_derive.py.
import { useMemo, useState } from "preact/hooks";
import { calculatorReport, type CalculatorReport } from "../lib/derive";
import type { ResolutionSpec } from "../lib/types";
import "./calculator.css";

type Mode = "convert" | "depth";

export default function Calculator() {
  const [mode, setMode] = useState<Mode>("convert");
  const [pixelsW, setPixelsW] = useState("");
  const [pixelsH, setPixelsH] = useState("");
  const [megapixels, setMegapixels] = useState("");
  const [shortSide, setShortSide] = useState("");
  const [longSide, setLongSide] = useState("");
  const [dpi, setDpi] = useState("");
  const [fileSizeMb, setFileSizeMb] = useState("55");
  const [bitDepth, setBitDepth] = useState("");
  const [fileType, setFileType] = useState("tiff");
  const [format, setFormat] = useState("35mm");
  const [frameSize, setFrameSize] = useState("6x6");

  const spec: ResolutionSpec | null = useMemo(() => {
    const num = (v: string): number | null => {
      const n = Number(v);
      return Number.isFinite(n) && n > 0 ? n : null;
    };
    const w = num(pixelsW);
    const h = num(pixelsH);
    const out: ResolutionSpec = {};
    if (w != null && h != null) out.pixels = [w, h];
    if (num(megapixels) != null) out.megapixels = num(megapixels)!;
    if (num(shortSide) != null) out.short_side_px = num(shortSide)!;
    if (num(longSide) != null) out.long_side_px = num(longSide)!;
    if (num(dpi) != null) out.dpi = num(dpi)!;
    if (num(fileSizeMb) != null) out.file_size_mb = num(fileSizeMb)!;
    return Object.keys(out).length ? out : null;
  }, [pixelsW, pixelsH, megapixels, shortSide, longSide, dpi, fileSizeMb]);

  const report: CalculatorReport | null = useMemo(() => {
    if (!spec) return null;
    return calculatorReport(
      spec,
      bitDepth ? Number(bitDepth) : null,
      fileType,
      format,
      format === "120" ? frameSize : null,
    );
  }, [spec, bitDepth, fileType, format, frameSize]);

  const depthReport = useMemo(() => {
    // "What depth is this TIFF?" (plan 2.3): pixels + file size -> D3.
    const w = Number(pixelsW);
    const h = Number(pixelsH);
    const size = Number(fileSizeMb);
    if (!Number.isFinite(w) || !Number.isFinite(h) || !Number.isFinite(size) || size <= 0)
      return null;
    return calculatorReport({ pixels: [w, h], file_size_mb: size }, null, "tiff", "35mm");
  }, [pixelsW, pixelsH, fileSizeMb]);

  const mpText = (r: CalculatorReport): string => {
    if (r.megapixels == null) return "—";
    const low = r.megapixels.toFixed(1);
    if (r.confidence === "range" && r.megapixels_high != null) {
      return `${low}–${r.megapixels_high.toFixed(1)} MP`;
    }
    return `${low} MP`;
  };

  const printText = (r: CalculatorReport): string => {
    if (r.largest_print == null) {
      if (r.online) return "Online only";
      if (r.online === false) return "Below online size";
      return "—";
    }
    const low = `Prints to ${r.largest_print[0]}×${r.largest_print[1]}″`;
    if (r.confidence === "range" && r.largest_print_high != null) {
      return `${low}–${r.largest_print_high[0]}×${r.largest_print_high[1]}″`;
    }
    return r.confidence === "estimated" ? `≈ ${low}` : low;
  };

  const confidenceNote: Record<string, string> = {
    exact: "published pixels or megapixels for this frame shape",
    converted: "converted from a published short side or DPI",
    estimated: "estimated from a size the lab published for another frame shape",
    range: "TIFF file size with unknown bit depth: a range of both readings",
  };

  return (
    <div class="calc">
      <div class="segmented calc-mode" role="group" aria-label="Calculator mode">
        <button aria-pressed={mode === "convert"} onClick={() => setMode("convert")}>
          Convert a scan listing
        </button>
        <button aria-pressed={mode === "depth"} onClick={() => setMode("depth")}>
          What depth is this TIFF?
        </button>
      </div>

      {mode === "convert" ? (
        <>
          <div class="calc-inputs">
            <label>
              Pixels, wide side
              <input type="number" min="0" placeholder="e.g. 3024" value={pixelsW} onInput={(e) => setPixelsW((e.target as HTMLInputElement).value)} />
            </label>
            <label>
              Pixels, tall side
              <input type="number" min="0" placeholder="e.g. 2005" value={pixelsH} onInput={(e) => setPixelsH((e.target as HTMLInputElement).value)} />
            </label>
            <label>
              or megapixels
              <input type="number" min="0" step="0.1" placeholder="e.g. 6.1" value={megapixels} onInput={(e) => setMegapixels((e.target as HTMLInputElement).value)} />
            </label>
            <label>
              or short side (px)
              <input type="number" min="0" placeholder="e.g. 2000" value={shortSide} onInput={(e) => setShortSide((e.target as HTMLInputElement).value)} />
            </label>
            <label>
              or long side (px)
              <input type="number" min="0" placeholder="e.g. 3000" value={longSide} onInput={(e) => setLongSide((e.target as HTMLInputElement).value)} />
            </label>
            <label>
              or DPI
              <input type="number" min="0" placeholder="e.g. 2400" value={dpi} onInput={(e) => setDpi((e.target as HTMLInputElement).value)} />
            </label>
            <label>
              or file size (MB)
              <input type="number" min="0" step="0.1" value={fileSizeMb} onInput={(e) => setFileSizeMb((e.target as HTMLInputElement).value)} />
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
              Bit depth <span class="meta">(per channel)</span>
              <select value={bitDepth} onChange={(e) => setBitDepth((e.target as HTMLSelectElement).value)}>
                <option value="">not known</option>
                <option value="8">8</option>
                <option value="16">16</option>
              </select>
            </label>
            <label>
              Film format
              <select value={format} onChange={(e) => setFormat((e.target as HTMLSelectElement).value)}>
                <option value="35mm">35mm</option>
                <option value="120">120</option>
              </select>
            </label>
            {format === "120" ? (
              <label>
                Frame size
                <select value={frameSize} onChange={(e) => setFrameSize((e.target as HTMLSelectElement).value)}>
                  {["645", "6x6", "6x7", "6x8", "6x9", "6x12", "6x17"].map((fs) => (
                    <option key={fs} value={fs}>
                      {fs}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
          </div>
          <div class="calc-output" aria-live="polite">
            {!report ? (
              <p class="meta">Enter what the lab publishes — any one unit is enough.</p>
            ) : (
              <dl>
                <div>
                  <dt>Pixels</dt>
                  <dd class="mono">
                    {report.pixels
                      ? `${report.pixels[0]}×${report.pixels[1]}${report.confidence === "converted" ? " (approx.)" : ""}`
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt>Megapixels</dt>
                  <dd class="mono">{mpText(report)}</dd>
                </div>
                <div>
                  <dt>Posting online</dt>
                  <dd class="mono">
                    {report.online == null ? "—" : report.online ? "Reaches the online level" : "Below online size"}
                  </dd>
                </div>
                <div>
                  <dt>Largest print at 300 DPI</dt>
                  <dd class="mono">{printText(report)}</dd>
                </div>
                <div>
                  <dt>Largest print at 200 DPI</dt>
                  <dd class="mono">
                    {report.print_200dpi
                      ? report.print_200dpi.standard
                        ? `Prints to ${report.print_200dpi.standard[0]}×${report.print_200dpi.standard[1]}″ (fine at normal viewing distance)`
                        : "—"
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt>Detail from the negative</dt>
                  <dd class="mono">
                    {report.detail
                      ? `${report.detail}${report.effective_dpi != null ? ` · about ${Math.round(report.effective_dpi).toLocaleString()} DPI` : ""}`
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt>File depth</dt>
                  <dd class="mono">{report.depth ?? "unknown"}</dd>
                </div>
              </dl>
            )}
            {report && confidenceNote[report.confidence] ? (
              <p class="meta">{confidenceNote[report.confidence]}.</p>
            ) : null}
            {report?.depth_warning ? <p class="meta">⚠ {report.depth_warning}</p> : null}
          </div>
        </>
      ) : (
        <>
          <div class="calc-inputs">
            <label>
              Pixels, wide side
              <input type="number" min="0" placeholder="e.g. 6774" value={pixelsW} onInput={(e) => setPixelsW((e.target as HTMLInputElement).value)} />
            </label>
            <label>
              Pixels, tall side
              <input type="number" min="0" placeholder="e.g. 4492" value={pixelsH} onInput={(e) => setPixelsH((e.target as HTMLInputElement).value)} />
            </label>
            <label>
              File size (MB)
              <input type="number" min="0" step="0.1" placeholder="e.g. 90" value={fileSizeMb} onInput={(e) => setFileSizeMb((e.target as HTMLInputElement).value)} />
            </label>
          </div>
          <div class="calc-output" aria-live="polite">
            {!depthReport ? (
              <p class="meta">Enter the pixel dimensions and the file size of an uncompressed TIFF.</p>
            ) : depthReport.depth ? (
              <dl>
                <div>
                  <dt>Bytes per pixel</dt>
                  <dd class="mono">
                    {(Number(fileSizeMb) / ((Number(pixelsW) * Number(pixelsH)) / 1_000_000)).toFixed(2)}
                  </dd>
                </div>
                <div>
                  <dt>Bit depth</dt>
                  <dd class="mono">{depthReport.depth}</dd>
                </div>
              </dl>
            ) : (
              <p class="meta">⚠ {depthReport.depth_warning}</p>
            )}
            <p class="meta">
              3 bytes per pixel means 8-bit; 6 means 16-bit. ±15% covers MB vs MiB
              and file headers.
            </p>
          </div>
        </>
      )}
    </div>
  );
}
