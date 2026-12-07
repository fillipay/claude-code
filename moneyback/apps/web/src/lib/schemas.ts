import { z } from "zod";

// Mirrors server validation (Zod never replaces it, §16.3).
export const nameSchema = z.object({
  first_name: z.string().trim().min(1, "First name is required").max(80),
  middle_name: z.string().trim().max(80).optional().or(z.literal("")),
  last_name: z.string().trim().min(1, "Last name is required").max(80),
});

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
    from_year: z.coerce.number().int().min(1900).max(2100).optional().or(z.nan()),
    to_year: z.coerce.number().int().min(1900).max(2100).optional().or(z.nan()),
  })
  .refine((a) => !(a.from_year && a.to_year) || a.from_year <= a.to_year, {
    message: "Start year must be before end year",
    path: ["to_year"],
  });

export type NameForm = z.infer<typeof nameSchema>;
export type AddressForm = z.infer<typeof addressSchema>;

export function emptyToNull<T extends Record<string, unknown>>(obj: T): { [K in keyof T]: T[K] | null } {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj)) {
    out[k] = v === "" || (typeof v === "number" && Number.isNaN(v)) ? null : v;
  }
  return out as { [K in keyof T]: T[K] | null };
}
