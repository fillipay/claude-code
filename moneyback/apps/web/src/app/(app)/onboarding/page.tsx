"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { api, idempotencyKey, unwrap } from "@/lib/api/client";
import { addressSchema, emptyToNull, nameSchema, type AddressForm, type AddressInput, type NameForm } from "@/lib/schemas";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";

const STEPS = ["Your name", "Other names", "Addresses", "Banks & employers", "Review"] as const;

function Field({ id, label, error, ...rest }: { id: string; label: string; error?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <div>
      <label htmlFor={id} className="label">
        {label}
      </label>
      <input id={id} className="input" aria-invalid={!!error} aria-describedby={error ? `${id}-err` : undefined} {...rest} />
      {error && (
        <p id={`${id}-err`} className="error">
          {error}
        </p>
      )}
    </div>
  );
}

export default function Onboarding() {
  const router = useRouter();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const profile = useQuery({ queryKey: ["profile"], queryFn: async () => unwrap(await api.GET("/v1/me/profile")) });
  const refresh = () => qc.invalidateQueries({ queryKey: ["profile"] });

  const legal = profile.data?.names.find((n) => n.kind === "legal");
  const nameForm = useForm<NameForm>({ resolver: zodResolver(nameSchema), values: { first_name: legal?.first_name ?? "", middle_name: legal?.middle_name ?? "", last_name: legal?.last_name ?? "" } });
  const otherForm = useForm<NameForm & { kind: "former" | "nickname" }>({ defaultValues: { kind: "former", first_name: "", last_name: "", middle_name: "" } });
  const addrForm = useForm<AddressInput, unknown, AddressForm>({
    resolver: zodResolver(addressSchema) as never,
    defaultValues: { line1: "", city: "", state: "", postal_code: "", from_year: "", to_year: "" },
  });
  const entityForm = useForm<{ kind: "bank" | "employer" | "brokerage" | "insurer" | "utility" | "other"; name: string }>({ defaultValues: { kind: "bank", name: "" } });
  const [terms, setTerms] = useState(false);
  const [starting, setStarting] = useState(false);
  const stepRef = useRef<HTMLDivElement>(null);
  const firstRender = useRef(true);
  useEffect(() => {
    // Move focus to the new step's heading so keyboard and screen-reader users follow along.
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    stepRef.current?.querySelector<HTMLElement>("h2")?.focus();
  }, [step]);

  async function run(fn: () => Promise<void>) {
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e);
    }
  }

  if (profile.isLoading) return <Loading />;
  const p = profile.data;

  return (
    <div className="max-w-2xl">
      <PageTitle sub="We only use this to search official lists. We never ask for your Social Security number.">
        Set up your search
      </PageTitle>
      <ol aria-label="Progress" className="mb-6 flex flex-wrap gap-2 text-sm">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined} className={`badge ${i === step ? "bg-brand-700 text-white" : "bg-ink-100 text-ink-700"}`}>
            {i + 1}. {s}
          </li>
        ))}
      </ol>
      <ErrorNote error={error} />

      <div ref={stepRef}>
      {step === 0 && (
        <form
          className="card space-y-4"
          onSubmit={nameForm.handleSubmit((v) =>
            run(async () => {
              if (!terms && !legal) throw new Error("terms");
              const body = { kind: "legal" as const, ...emptyToNull(v), last_name: v.last_name };
              if (legal) unwrap(await api.PATCH("/v1/me/profile/names/{name_id}", { params: { path: { name_id: legal.id } }, body }));
              else {
                unwrap(await api.POST("/v1/me/consents", { body: { kind: "terms", version: "2026-01", granted: true } }));
                unwrap(await api.POST("/v1/me/consents", { body: { kind: "privacy", version: "2026-01", granted: true } }));
                unwrap(await api.POST("/v1/me/profile/names", { body }));
              }
              await refresh();
              setStep(1);
            }),
          )}
        >
          <h2 tabIndex={-1} className="text-lg font-semibold focus:outline-none">Your current legal name</h2>
          <Field id="first_name" label="First name" error={nameForm.formState.errors.first_name?.message} {...nameForm.register("first_name")} />
          <Field id="middle_name" label="Middle name or initial (optional)" {...nameForm.register("middle_name")} />
          <Field id="last_name" label="Last name" error={nameForm.formState.errors.last_name?.message} {...nameForm.register("last_name")} />
          {!legal && (
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} />
              <span>I agree to the Terms of Service and Privacy Policy.</span>
            </label>
          )}
          <button type="submit" className="btn-primary" disabled={!legal && !terms}>
            Continue
          </button>
        </form>
      )}

      {step === 1 && (
        <div className="card space-y-4">
          <h2 tabIndex={-1} className="text-lg font-semibold focus:outline-none">Other names you have used</h2>
          <p className="text-sm text-ink-700">Former names (for example before marriage) and nicknames help us find older records.</p>
          <ul className="list-disc pl-5 text-sm">
            {p?.names
              .filter((n) => n.kind !== "legal")
              .map((n) => (
                <li key={n.id}>
                  {[n.first_name, n.last_name].filter(Boolean).join(" ")} <span className="text-ink-500">({n.kind})</span>
                </li>
              ))}
          </ul>
          <form
            className="grid gap-3 sm:grid-cols-2"
            onSubmit={otherForm.handleSubmit((v) =>
              run(async () => {
                unwrap(await api.POST("/v1/me/profile/names", { body: { kind: v.kind, first_name: v.first_name || null, last_name: v.last_name } }));
                otherForm.reset();
                await refresh();
              }),
            )}
          >
            <div>
              <label htmlFor="other_kind" className="label">
                Type
              </label>
              <select id="other_kind" className="input" {...otherForm.register("kind")}>
                <option value="former">Former name</option>
                <option value="nickname">Nickname</option>
              </select>
            </div>
            <Field id="other_first" label="First name" {...otherForm.register("first_name")} />
            <Field
              id="other_last"
              label="Last name"
              error={otherForm.formState.errors.last_name?.message}
              {...otherForm.register("last_name", { validate: (v) => !!v.trim() || "Last name is required" })}
            />
            <div className="flex items-end">
              <button type="submit" className="btn-secondary" disabled={otherForm.formState.isSubmitting}>
                Add name
              </button>
            </div>
          </form>
          <div className="flex gap-3">
            <button type="button" className="btn-secondary" onClick={() => setStep(0)}>
              Back
            </button>
            <button type="button" className="btn-primary" onClick={() => setStep(2)}>
              Continue
            </button>
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="card space-y-4">
          <h2 tabIndex={-1} className="text-lg font-semibold focus:outline-none">Where have you lived?</h2>
          <p className="text-sm text-ink-700">Add your current address and past addresses. Older addresses find older money.</p>
          <ul className="list-disc pl-5 text-sm" data-testid="address-list">
            {p?.addresses.map((a) => (
              <li key={a.id}>
                {[a.line1, a.city, a.state, a.postal_code].filter(Boolean).join(", ")}
                {a.from_year ? ` (${a.from_year}–${a.to_year ?? "now"})` : ""}
              </li>
            ))}
          </ul>
          <form
            className="grid gap-3 sm:grid-cols-2"
            onSubmit={addrForm.handleSubmit((v) =>
              run(async () => {
                const c = emptyToNull(v);
                unwrap(
                  await api.POST("/v1/me/profile/addresses", {
                    body: { line1: c.line1 ?? null, city: v.city, state: v.state, postal_code: c.postal_code ?? null, from_year: c.from_year ?? null, to_year: c.to_year ?? null },
                  }),
                );
                addrForm.reset();
                await refresh();
              }),
            )}
          >
            <div className="sm:col-span-2">
              <Field id="line1" label="Street address" autoComplete="street-address" {...addrForm.register("line1")} />
            </div>
            <Field id="city" label="City" error={addrForm.formState.errors.city?.message} {...addrForm.register("city")} />
            <Field id="state" label="State (2 letters)" maxLength={2} error={addrForm.formState.errors.state?.message} {...addrForm.register("state")} />
            <Field id="postal_code" label="ZIP code" inputMode="numeric" error={addrForm.formState.errors.postal_code?.message} {...addrForm.register("postal_code")} />
            <div className="grid grid-cols-2 gap-2">
              <Field id="from_year" label="From year" inputMode="numeric" error={addrForm.formState.errors.from_year?.message} {...addrForm.register("from_year")} />
              <Field id="to_year" label="To year" inputMode="numeric" error={addrForm.formState.errors.to_year?.message} {...addrForm.register("to_year")} />
            </div>
            <div>
              <button type="submit" className="btn-secondary" disabled={addrForm.formState.isSubmitting}>
                Add address
              </button>
            </div>
          </form>
          <div className="flex gap-3">
            <button type="button" className="btn-secondary" onClick={() => setStep(1)}>
              Back
            </button>
            <button type="button" className="btn-primary" disabled={!p?.addresses.length} onClick={() => setStep(3)}>
              Continue
            </button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="card space-y-4">
          <h2 tabIndex={-1} className="text-lg font-semibold focus:outline-none">Banks and employers (optional)</h2>
          <p className="text-sm text-ink-700">Names of banks or employers you have had help us tell your records apart from someone with the same name.</p>
          <ul className="list-disc pl-5 text-sm">
            {p?.entities.map((e) => (
              <li key={e.id}>
                {e.name} <span className="text-ink-500">({e.kind})</span>
              </li>
            ))}
          </ul>
          <form
            className="grid gap-3 sm:grid-cols-3"
            onSubmit={entityForm.handleSubmit((v) =>
              run(async () => {
                unwrap(await api.POST("/v1/me/profile/entities", { body: { kind: v.kind, name: v.name } }));
                entityForm.reset();
                await refresh();
              }),
            )}
          >
            <div>
              <label htmlFor="entity_kind" className="label">
                Type
              </label>
              <select id="entity_kind" className="input" {...entityForm.register("kind")}>
                <option value="bank">Bank</option>
                <option value="employer">Employer</option>
                <option value="brokerage">Brokerage</option>
                <option value="insurer">Insurer</option>
                <option value="utility">Utility</option>
                <option value="other">Other</option>
              </select>
            </div>
            <Field
              id="entity_name"
              label="Name"
              error={entityForm.formState.errors.name?.message}
              {...entityForm.register("name", { validate: (v) => !!v.trim() || "Name is required" })}
            />
            <div className="flex items-end">
              <button type="submit" className="btn-secondary" disabled={entityForm.formState.isSubmitting}>
                Add
              </button>
            </div>
          </form>
          <div className="flex gap-3">
            <button type="button" className="btn-secondary" onClick={() => setStep(2)}>
              Back
            </button>
            <button type="button" className="btn-primary" onClick={() => setStep(4)}>
              Continue
            </button>
          </div>
        </div>
      )}

      {step === 4 && p && (
        <div className="card space-y-4">
          <h2 tabIndex={-1} className="text-lg font-semibold focus:outline-none">Ready to search</h2>
          <p className="text-sm text-ink-700">
            We&apos;ll search {p.names.length} name{p.names.length === 1 ? "" : "s"} across {p.addresses.length} address
            {p.addresses.length === 1 ? "" : "es"}. Profile completeness: {p.completeness_score}%.
          </p>
          <div className="flex gap-3">
            <button type="button" className="btn-secondary" onClick={() => setStep(3)}>
              Back
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={starting}
              onClick={() =>
                run(async () => {
                  setStarting(true);
                  const scan = unwrap(await api.POST("/v1/scans", { headers: { "Idempotency-Key": idempotencyKey() } }));
                  router.push(`/scan/${scan.id}`);
                }).finally(() => setStarting(false))
              }
            >
              {starting ? "Starting…" : "Start my search"}
            </button>
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
