// /llms.txt (plan 2.6): what the site is, how prices and scan levels are
// defined, and where the job pages and data files are.
import type { APIRoute } from "astro";
import { jobPagePaths } from "../lib/derive";
import { siteData } from "../data";

export const GET: APIRoute = () => {
  const { city } = siteData;
  const lines = [
    `# ${city.name} film lab prices`,
    "",
    `filmlabs compares film photo labs in ${city.name}: developing and scan prices, locations, hours, scanners. Every fact below is also plain text in the HTML pages; nothing needs JavaScript.`,
    "",
    "## How prices and scan levels are defined",
    "",
    "- Every price is a dated reading; the newest is shown, with its source. Totals are developing + scan, the cheapest way each lab sells it (bundle or separate prices).",
    "- Every scan is measured three ways, never merged: online level (short side >= 1080 px, the width Instagram displays), largest print at 300 DPI, and detail captured from the negative (Full detail at 4,000 DPI; Beyond 35mm / Less detail than a 35mm scan on 120). Bit depth is a separate measure.",
    `- Definitions, sources and a calculator: ${city.site_url}/guides/scans/`,
    `- Why 120 scans can hold less detail than a 35mm scan: ${city.site_url}/guides/scans/120-detail/`,
    "",
    "## Job pages",
    "",
    "One static page per job and use (develop-only, cheapest, online [the bare path], prints-8x10, prints-11x14, prints-16x20, full-detail):",
    "",
    ...jobPagePaths().map((p) => `${city.site_url}${p}/`),
    "",
    "## Lab pages and data files (CC BY 4.0)",
    "",
    ...siteData.labs.map((lab) => `${city.site_url}/labs/${lab.slug}/ (JSON: ${city.site_url}/labs/${lab.slug}.json)`),
    "",
    `- All labs: ${city.site_url}/data/labs.json`,
    `- Standard quotes per lab and job: ${city.site_url}/data/quotes.json`,
    `- Everything as one SQLite database: ${city.site_url}/data/filmlabs.db`,
    `- Equipment glossary: ${city.site_url}/equipment/`,
    `- Compare labs (up to four, in the URL): ${city.site_url}/compare/`,
    `- About the project and the data: ${city.site_url}/about/`,
    `- Data downloads and the city price index: ${city.site_url}/data/`,
    `- Contribute a price or a lab: ${city.site_url}/contribute/`,
    `- Sitemap: ${city.site_url}/sitemap.xml`,
  ];
  return new Response(lines.filter((l) => l !== "").join("\n") + "\n", {
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
};
