// Job picker option constants (plan 2.1), shared by the Finder and the
// Compare page so both offer the same choices under the same labels.
import type { ScanChoice } from "./derive";
import type { Process } from "./types";

export const PROCESSES: { value: Process; label: string }[] = [
  { value: "c41", label: "C-41" },
  { value: "bw", label: "B&W" },
  { value: "e6", label: "E-6" },
];

export const PROCESS_LABELS: Record<Process, string> = Object.fromEntries(
  PROCESSES.map((p) => [p.value, p.label]),
) as Record<Process, string>;

// Scan uses (plan 2.1): what the scan is for. "Prints up to" is a
// separate select (PRINT_SIZES below) that sets scan to "prints-<w>x<h>".
export const USE_CHOICES: { value: ScanChoice; label: string }[] = [
  { value: "none", label: "Develop only" },
  { value: "online", label: "Posting online" },
  { value: "cheapest", label: "Cheapest, any size" },
  { value: "full-detail", label: "Full detail" },
  { value: "biggest", label: "Biggest scan" },
];

export const PRINT_SIZES: { value: string; label: string }[] = [
  { value: "4x6", label: "4×6" },
  { value: "5x7", label: "5×7" },
  { value: "8x10", label: "8×10" },
  { value: "11x14", label: "11×14" },
  { value: "16x20", label: "16×20" },
  { value: "20x24", label: "20×24" },
  { value: "24x36", label: "24×36" },
];

export const FRAME_SIZES = ["645", "6x6", "6x7", "6x9"] as const;

export const TURNAROUND_RANK: Record<string, number> = {
  "same-day": 0,
  "1d": 1,
  "2d": 2,
  "3d": 3,
  "4d": 4,
  "5d": 5,
  "6d": 6,
  "7d": 7,
};

export const DELIVERY_LABELS: Record<string, string> = {
  download: "Download",
  email: "Email",
  usb: "USB",
  cd: "CD",
  ftp: "FTP",
};

export const SPECIALTY_CHIPS: { value: string; label: string }[] = [
  { value: "drum", label: "Drum" },
  { value: "virtual-drum", label: "Flextight/Imacon" },
  { value: "flatbed", label: "Flatbed" },
  { value: "rental", label: "Scanner rental" },
  { value: "sheet", label: "Develops sheet film" },
];

/** Turnaround as text: "3-day", "same-day" (plan 4.3). */
export function turnaroundText(turnaround: string | null): string {
  if (!turnaround) return "turnaround —";
  return turnaround === "same-day" ? "same-day" : `${turnaround.slice(0, -1)}-day`;
}
