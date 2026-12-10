// Per-lab data file (plan 2.6): /labs/<slug>.json — the lab exactly as
// exported from the validated YAML, for agents and reuse.
import type { APIRoute } from "astro";
import { siteData } from "../../data";

export function getStaticPaths() {
  return siteData.labs.map((lab) => ({ params: { slug: lab.slug } }));
}

export const GET: APIRoute = ({ params }) => {
  const lab = siteData.labs.find((l) => l.slug === params.slug);
  if (!lab) return new Response("Not found", { status: 404 });
  return new Response(JSON.stringify(lab, null, 2) + "\n", {
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
};
