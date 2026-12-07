import Link from "next/link";

/** Public landing page (server component). */
export default function Landing() {
  return (
    <main id="main" className="mx-auto max-w-3xl px-6 py-16">
      <p className="text-sm font-semibold uppercase tracking-wide text-brand-700">MoneyBack</p>
      <h1 className="mt-2 text-4xl font-bold">Find money that may be held in your name.</h1>
      <p className="mt-4 text-lg text-ink-700">
        States hold billions in forgotten bank balances, uncashed checks and deposits. We search official
        state lists and open class-action settlements for you, then walk you through claiming it yourself on
        the official site.
      </p>
      <div className="mt-8 flex gap-3">
        <Link href="/login" className="btn-primary">
          Start a free search
        </Link>
        <Link href="/login" className="btn-secondary">
          Sign in
        </Link>
      </div>
      <section aria-labelledby="free" className="card mt-12">
        <h2 id="free" className="text-lg font-semibold">
          Claiming from the state is always free
        </h2>
        <p className="mt-2 text-ink-700">
          You never have to pay anyone to claim unclaimed property from a state. MoneyBack helps you find and
          track it, and we never file, sign, or submit anything for you.
        </p>
      </section>
    </main>
  );
}
