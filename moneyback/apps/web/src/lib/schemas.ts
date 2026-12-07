import { z } from "zod";

// Mirrors server validation (Zod never replaces it, §16.3).
export const nameSchema = z.object({
  first_name: z.string().trim().min(1, "First name is required").max(80),
  middle_name: z.string().trim().max(80).optional().or(z.literal("")),
  last_name: z.string().trim().min(1, "Last name is required").max(80),
});

/** Blank or whitespace → undefined (optional); otherwise must be a 4-digit year. Text inputs
 * deliver "" for empty fields, which z.coerce.number() would turn into 0 and reject. */
const optionalYear = z.preprocess(
  (v) => (typeof v === "string" && v.trim() === "" ? undefined : typeof v === "string" ? Number(v.trim()) : v),
  z.number({ invalid_type_error: "Use a 4-digit year" }).int("Use a 4-digit year").min(1900, "Use a 4-digit year").max(2100, "Use a 4-digit year").optional(),
);

export const addressSchema = z
  .object({
    line1: z.string().trim().max(120).optional().or(z.literal("")),
    city: z.string().trim().min(1, "City is required").max(80),
    state: z.string().trim().toUpperCase().regex(/^[A-Z]{2}$/, "Use a 2-letter state code"),
    postal_code: z
      .string()
      .trim()
      .regex(/^\d{5}(-\d{4})?$/, "Use a 5-digit ZIP")
      .optional()
      .or(z.literal("")),
    from_year: optionalYear,
    to_year: optionalYear,
  })
  .refine((a) => !(a.from_year && a.to_year) || a.from_year <= a.to_year, {
    message: "Start year must be before end year",
    path: ["to_year"],
  });

export type NameForm = z.infer<typeof nameSchema>;
export type AddressForm = z.output<typeof addressSchema>;
/** What the inputs hold before validation (years are text). */
export type AddressInput = Omit<AddressForm, "from_year" | "to_year"> & { from_year?: string; to_year?: string };

export function emptyToNull<T extends Record<string, unknown>>(obj: T): { [K in keyof T]: T[K] | null } {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj)) {
    out[k] = v === "" || (typeof v === "number" && Number.isNaN(v)) ? null : v;
  }
  return out as { [K in keyof T]: T[K] | null };
}
