"use client";

import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/lib/api/client";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";

/** Sources we don't ingest are deep links only (no scraping, §4). */
export default function OtherPlaces() {
  const q = useQuery({ queryKey: ["other-places"], queryFn: async () => unwrap(await api.GET("/v1/other-places")) });
  return (
    <div className="space-y-4">
      <PageTitle sub="Official places to search yourself. We link to them; we don't search them for you.">Other places to look</PageTitle>
      <ErrorNote error={q.error} />
      {q.isLoading && <Loading />}
      <ul className="grid gap-3 sm:grid-cols-2">
        {q.data?.map((p) => (
          <li key={p.code} className="card">
            <p className="font-semibold">{p.name}</p>
            <p className="text-sm text-ink-500">{p.state ?? "Nationwide"}</p>
            <a href={p.url} target="_blank" rel="noopener noreferrer" className="text-sm">
              Search on the official site
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
