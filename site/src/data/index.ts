// The generated site JSON, typed as SiteData. JSON imports infer
// widened string types, so one cast here keeps every consumer clean.
import raw from "./site.json";
import type { SiteData } from "../lib/types";

export const siteData = raw as unknown as SiteData;
