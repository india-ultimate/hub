import { For, Show } from "solid-js";

import { ink, tint } from "../../homeTones";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";
import DidYouKnow from "./DidYouKnow";

const TONES = ["peacock", "saffron", "green", "marigold", "indigo", "saffron"];

const ByTheNumbers = props => (
  <section class="mt-10 md:mt-12">
    <h2 class="font-display text-2xl font-extrabold text-gray-900 md:text-3xl">
      By the numbers
      <Dot tone="green" />
    </h2>
    <Show when={props.error}>
      <LoadError class="mt-4" onRetry={props.onRetry} />
    </Show>
    <Show when={props.stats?.first_year}>
      <p class="mt-1 text-sm font-semibold text-gray-600">
        Every tournament run on Hub since {props.stats.first_year}.
      </p>
    </Show>
    <Show when={!props.error}>
      <div class="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <DidYouKnow facts={props.stats?.facts} />
        <div class="grid grid-cols-2 gap-2 sm:grid-cols-3 md:gap-3">
          <For
            each={props.stats?.tiles || Array.from({ length: 6 })}
            fallback={null}
          >
            {(t, i) => (
              <div
                class={`min-h-[72px] rounded-2xl p-3 md:p-5 ${tint[TONES[i()]]}`}
              >
                <Show when={t}>
                  <div
                    class={`font-display text-2xl font-extrabold md:text-4xl ${
                      ink[TONES[i()]]
                    }`}
                  >
                    {Number(t.value).toLocaleString("en-US")}
                  </div>
                  <div
                    class={`mt-0.5 text-[11px] font-bold md:text-sm ${
                      ink[TONES[i()]]
                    }`}
                  >
                    {t.label}
                  </div>
                </Show>
              </div>
            )}
          </For>
        </div>
      </div>
    </Show>
  </section>
);

export default ByTheNumbers;
