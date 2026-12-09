// Types mirroring the site JSON exported from the Pydantic schema
// (src/filmlabs/schema.py). Kept in sync by tests that compare a
// built page against the YAML.

export type Process = "c41" | "bw" | "e6";
export type RollFormat = "35mm" | "120";
export type SheetFormat = "4x5" | "5x7" | "8x10";
export type FilmFormat = RollFormat | SheetFormat;
export type FrameSize =
  | "645"
  | "6x6"
  | "6x7"
  | "6x8"
  | "6x9"
  | "6x12"
  | "6x17"
  | "all"
  | "unknown";
export type SizeClass = "S" | "M" | "L" | "XL";
export type PriceKind = "exact" | "from";
export type DeliveryMethod = "download" | "email" | "usb" | "cd" | "ftp";

export interface Source {
  type: string;
  url?: string | null;
  submission?: string | null;
  ref?: string | null;
}

export interface PriceReading {
  amount: number;
  kind: PriceKind;
  date: string; // ISO date
  source: Source;
}

export interface PricesAsOf {
  date: string;
  source: Source;
}

export interface Contact {
  email?: string | null;
  instagram?: string | null;
}

export interface LabLocation {
  address: string;
  area: string;
  lat?: number | null;
  lng?: number | null;
  phone?: string | null;
  hours?: string | null;
  hours_verified?: string | null;
}

export interface Developing {
  format: RollFormat;
  process: Process;
  price: PriceReading[];
  turnaround?: string | null;
}

export interface AddOn {
  label: string;
  price: PriceReading[];
}

export interface ResolutionSpec {
  // The size exactly as the lab publishes it, in the lab's own units
  // (plan 6.2); derive applies the 6.5.2 rules.
  pixels?: [number, number] | null;
  megapixels?: number | null;
  short_side_px?: number | null;
  long_side_px?: number | null;
  dpi?: number | null;
  file_size_mb?: number | null;
  not_published?: string | null;
  source?: Source | null;
}

export interface ScanVariant {
  formats?: RollFormat[] | null; // None = all of the option's formats
  processes?: Process[] | null; // None = all of the option's processes
  frame_sizes: FrameSize[]; // defaults to ["all"] when the lab omits it
  pixels?: [number, number] | null; // legacy until the Phase 2c migration
  file_size_mb?: number | null; // legacy until the Phase 2c migration
  resolution?: ResolutionSpec | null;
  price: PriceReading[];
}

export interface RollScan {
  label: string;
  formats: RollFormat[];
  processes: Process[];
  includes_dev: boolean | "unknown";
  billing: "per_roll" | "per_frame";
  file_type?: "jpeg" | "tiff" | "raw" | null;
  file_size_mb?: number | null; // legacy until the Phase 2c migration
  bit_depth?: 8 | 16 | 24 | 32 | 48 | null; // per channel after the 2c migration
  resolution?: ResolutionSpec | null;
  scanner?: string | null;
  price?: PriceReading[] | null;
  variants?: ScanVariant[] | null;
  add_ons?: AddOn[] | null;
}

export interface SpecialtyVariant {
  formats: FilmFormat[];
  price?: PriceReading[] | null;
  output?: string | null;
  quote_required: boolean;
}

export interface SpecialtyScan {
  type: "drum" | "virtual-drum" | "flatbed" | "camera" | "rental" | "other";
  label: string;
  billing: "per_frame" | "per_hour" | "quote";
  scanner?: string | null;
  variants: SpecialtyVariant[];
  notes?: string | null;
}

export interface SheetFilm {
  develops?: Process[] | null;
  sizes: SheetFormat[];
  price_per_sheet?: PriceReading[] | null;
  notes?: string | null;
}

export interface Lab {
  slug: string;
  name: string;
  status: "open" | "closed" | "unverified";
  website?: string | null;
  contact?: Contact | null;
  locations: LabLocation[];
  delivery: DeliveryMethod[];
  minimum_charge?: number | null;
  notes?: string | null;
  prices_as_of?: PricesAsOf | null;
  developing: Developing[];
  roll_scans: RollScan[];
  specialty_scans: SpecialtyScan[];
  sheet_film?: SheetFilm | null;
  processing_equipment: string[];
}

export interface EquipmentEntry {
  id: string;
  name: string;
  kind: "scanner" | "processor";
  category: string;
  description: string;
}

export interface City {
  name: string;
  short_name: string;
  site_url: string;
  map: { center: [number, number]; zoom: number };
  bounds: [[number, number], [number, number]];
  area_label: string;
  areas: string[];
  currency: string;
  locale: string;
  units: "in" | "cm";
  timezone: string;
  phone_region: string;
  form?: { tally_id: string } | null;
}

export interface SiteData {
  city: City;
  equipment: EquipmentEntry[];
  labs: Lab[];
}
