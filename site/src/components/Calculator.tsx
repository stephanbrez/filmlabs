// Scan resolution calculator (plan 2.3), built on calculatorReport() in
// ../lib/derive — the same functions that classify lab scans, so the
// guide and the site cannot disagree. The Python reference pins the
// behaviour in tests/unit/test_derive.py.
import { useMemo, useState } from "preact/hooks";
import { calculatorReport, type CalculatorReport } from "../lib/derive";
import type { ResolutionSpec } from "../lib/types";
import "./calculator.css";

export default function Calculator() {
  const [fileSizeMb, setFileSizeMb] = useState("55");
  const [bitDepth, setBitDepth] = useState("");
  const [fileType, setFileType] = useState("tiff");
  const [format, setFormat] = useState("35mm");

  const report: CalculatorReport | null = useMemo(() => {
    const size = Number(fileSizeMb);
    if (!Number.isFinite(size) || size <= 0) return null;
    const spec: ResolutionSpec = { file_size_mb: size };
    return calculatorReport(spec, bitDepth ? Number(bitDepth) : null, fileType, format);
  }, [fileSizeMb, bitDepth, fileType, format]);

  const fmtSize = (s: [number, number] | null) =>
    s ? `${s[0]}×${s[1]} in` : "smaller than 4×6";

  const mpText = (r: CalculatorReport): string => {
    if (r.megapixels == null) return "—";
    const low = r.megapixels.toFixed(1);
    if (r.confidence === "range" && r.megapixels_high != null) {
      return `${low}–${r.megapixels_high.toFixed(1)} MP`;
    }
    return `${low} MP`;
  };

  const classText = (r: CalculatorReport): string => {
    if (r.size_class == null) return "—";
    if (r.confidence === "range" && r.size_class_high != null) {
      return `${r.size_class}–${r.size_class_high}`;
    }
    if (r.confidence === "estimated") return `≈${r.size_class}`;
    return r.size_class;
  };

  return (
    <div class="calc">
      <div class="calc-inputs">
        <label>
          File size (MB)
          <input type="number" min="0" step="0.1" value={fileSizeMb} onInput={(e) => setFileSizeMb((e.target as HTMLInputElement).value)} />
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
        ) : report.megapixels == null ? (
          <p class="meta">
            {fileType === "jpeg" || fileType === "raw"
              ? "A JPEG or raw file size doesn't tell us the resolution: compression varies too much. Enter the lab's pixel dimensions or DPI instead."
              : "Not enough information."}
          </p>
        ) : (
          <dl>
            <div>
              <dt>Megapixels</dt>
              <dd class="mono">{mpText(report)}</dd>
            </div>
            <div>
              <dt>Size class ({format})</dt>
              <dd class="mono">{classText(report)}</dd>
            </div>
            <div>
              <dt>File depth</dt>
              <dd class="mono">{report.depth ?? "unknown"}</dd>
            </div>
            <div>
              <dt>Largest print at 300 DPI</dt>
              <dd class="mono">{report.print_300dpi ? fmtSize(report.print_300dpi.standard) : "—"}</dd>
            </div>
            <div>
              <dt>Largest print at 200 DPI</dt>
              <dd class="mono">{report.print_200dpi ? fmtSize(report.print_200dpi.standard) : "—"}</dd>
            </div>
          </dl>
        )}
        {report?.confidence === "range" ? (
          <p class="meta">
            A TIFF file size with unknown bit depth is a range: 8-bit files hold twice
            as many megapixels as 16-bit ones. The lower reading decides the class.
          </p>
        ) : null}
        {report?.confidence === "estimated" ? (
          <p class="meta">* estimated from the file size and the stated bit depth</p>
        ) : null}
      </div>
    </div>
  );
}
