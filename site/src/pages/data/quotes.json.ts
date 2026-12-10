// Standard-quote data file (plan 2.6): /data/quotes.json — the Python
// reference's quote totals for every lab and job (the parity fixture),
// with the CC BY 4.0 notice.
import type { APIRoute } from "astro";
import quotes from "../../data/quotes.json";

export const GET: APIRoute = () =>
  new Response(
    JSON.stringify(
      {
        license: "CC BY 4.0",
        attribution: "filmlabs — https://filmlabsnyc.com",
        ...quotes,
      },
      null,
      2,
    ) + "\n",
    { headers: { "Content-Type": "application/json; charset=utf-8" } },
  );
