"use client";

import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/lib/api/client";
import { useMe } from "@/lib/hooks";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";

/** Minimal ops console (read-only). Write actions stay in the API (MFA + audit-logged). */
export default function Admin() {
  const me = useMe();
  const isStaff = !!me.data && me.data.role !== "user";
  const sources = useQuery({ queryKey: ["admin", "sources"], enabled: isStaff, queryFn: async () => unwrap(await api.GET("/v1/admin/sources")) });
  const runs = useQuery({ queryKey: ["admin", "runs"], enabled: isStaff, queryFn: async () => unwrap(await api.GET("/v1/admin/runs")) });
  if (me.isLoading) return <Loading />;
  if (!isStaff) return <p className="card">You don&apos;t have access to this page.</p>;
  return (
    <div className="space-y-5">
      <PageTitle>Operations</PageTitle>
      <ErrorNote error={sources.error ?? runs.error} />
      <section className="card overflow-x-auto" aria-labelledby="src-h">
        <h2 id="src-h" className="mb-2 font-semibold">
          Data sources
        </h2>
        <table className="w-full text-left text-sm">
          <thead>
            <tr>
              <th scope="col">Code</th>
              <th scope="col">State</th>
              <th scope="col">Status</th>
              <th scope="col">Legal approved</th>
            </tr>
          </thead>
          <tbody>
            {sources.data?.map((s) => (
              <tr key={s.code}>
                <td>{s.code}</td>
                <td>{s.state ?? "—"}</td>
                <td>{s.status}</td>
                <td>{s.legal_approved ? "yes" : "no"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="card overflow-x-auto" aria-labelledby="runs-h">
        <h2 id="runs-h" className="mb-2 font-semibold">
          Ingestion runs
        </h2>
        <table className="w-full text-left text-sm">
          <thead>
            <tr>
              <th scope="col">Source</th>
              <th scope="col">Status</th>
              <th scope="col">Rows</th>
            </tr>
          </thead>
          <tbody>
            {runs.data?.map((r) => (
              <tr key={r.id}>
                <td>{r.source_code}</td>
                <td>{r.status}</td>
                <td>{r.rows_loaded ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
