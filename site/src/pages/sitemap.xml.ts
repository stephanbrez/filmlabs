// sitemap.xml (plan 2.6): every job page, lab page, guide page and the
// data files. No dependency: the paths come from the same helpers the
// pages use.
import type { APIRoute } from "astro";
import { jobPagePaths } from "../lib/derive";
import { siteData } from "../data";

export const GET: APIRoute = () => {
  const base = siteData.city.site_url.replace(/\/$/, "");
  const paths = [
    "/",
    ...jobPagePaths(),
    "/labs/",
    ...siteData.labs.map((lab) => `/labs/${lab.slug}/`),
    "/guides/scans/",
    "/guides/scans/size-classes/",
    "/guides/scans/how-labs-list-sizes/",
    "/guides/scans/bit-depth/",
    "/guides/scans/file-size/",
    "/guides/scans/translation-table/",
    "/guides/scans/120-detail/",
    "/equipment/",
    "/data/",
    "/compare/",
    "/about/",
    "/contribute/",
  ];
  const urls = paths
    .map((p) => `  <url><loc>${base}${p.replace(/\/$/, "")}/</loc></url>`)
    .join("\n");
  return new Response(
    `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`,
    { headers: { "Content-Type": "application/xml; charset=utf-8" } },
  );
};
