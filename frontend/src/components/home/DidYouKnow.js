import { A } from "@solidjs/router";
import { createEffect, createSignal, Show } from "solid-js";

const DidYouKnow = props => {
  const [index, setIndex] = createSignal(null);
  const [swapped, setSwapped] = createSignal(false);
  const facts = () => props.facts || [];
  createEffect(() => {
    const n = facts().length;
    if (n && (index() === null || index() >= n)) {
      setIndex(Math.floor(Math.random() * n));
    }
  });
  const current = () => (index() === null ? null : facts()[index()]);
  const another = () => {
    const n = facts().length;
    if (n > 1 && index() !== null) {
      setSwapped(true);
      setIndex((index() + 1 + Math.floor(Math.random() * (n - 1))) % n);
    }
  };

  return (
    <div class="flex min-h-[200px] flex-col rounded-3xl bg-field-indigo-500 p-5 text-white md:p-8">
      <div class="flex items-center justify-between gap-2">
        <div class="text-xs font-bold uppercase tracking-wider text-field-marigold-500">
          Did you know
        </div>
        <Show when={facts().length > 1}>
          <button
            type="button"
            onClick={another}
            class="lift min-h-[40px] rounded-full bg-white/10 px-4 text-xs font-bold hover:bg-white/20"
          >
            Another →
          </button>
        </Show>
      </div>
      <div class="flex-1" aria-live={swapped() ? "polite" : "off"}>
        <Show when={current()}>
          {f => (
            <>
              <div class="mt-2 flex flex-wrap items-baseline gap-x-3">
                <span class="font-display text-5xl font-extrabold text-field-marigold-500 md:text-7xl">
                  {f().value}
                </span>
                <span class="font-display text-xl font-extrabold md:text-3xl">
                  {f().label}
                </span>
              </div>
              <p class="mt-2 text-sm font-semibold text-white/90 md:text-base">
                <Show when={f().link} fallback={f().detail}>
                  <A
                    href={f().link}
                    class="underline decoration-white/40 hover:decoration-white focus-visible:decoration-white"
                  >
                    {f().detail}
                  </A>
                </Show>
              </p>
            </>
          )}
        </Show>
      </div>
    </div>
  );
};

export default DidYouKnow;
