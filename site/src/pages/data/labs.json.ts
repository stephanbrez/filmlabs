// All-labs data file (plan 2.6): /data/labs.json with the CC BY 4.0
// notice. Each entry matches the per-lab schema.
import type { APIRoute } from "astro";
import { siteData } from "../../data";

export const GET: APIRoute = () =>
  new Response(
    JSON.stringify(
      {
        license: "CC BY 4.0",
        attribution: "filmlabs — https://filmlabsnyc.com",
        labs: siteData.labs,
      },
      null,
      2,
    ) + "\n",
    { headers: { "Content-Type": "application/json; charset=utf-8" } },
  );
