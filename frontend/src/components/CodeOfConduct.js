import { A, useParams } from "@solidjs/router";
import { inboxStack } from "solid-heroicons/solid";
import { createSignal, Match, Show, Switch } from "solid-js";

import text from "../markdowns/code-of-conduct.md";
import { useStore } from "../store";
import { displayDate, getCookie, getPlayer } from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import GuardianCard from "./guardians/GuardianCard";
import ReasonButton from "./registration/ReasonButton";
import StyledMarkdown from "./StyledMarkdown";
import Card from "./ui/Card";
import PageTitle from "./ui/PageTitle";
import SuccessMoment from "./ui/SuccessMoment";

// No class map: the typography plugin's prose styles set a readable
// size, line height and measure for long text on a phone.
const Text = () => (
  <Card class="prose max-w-none text-base leading-relaxed prose-headings:font-display prose-headings:font-extrabold prose-a:text-field-indigo-500">
    <StyledMarkdown markdown={text} classMap={{}} headingIds={false} />
  </Card>
);

// This season's Safeguarding Code of Conduct, agreed like the waiver: by an
// adult for themselves, or by a minor's guardian on their behalf.
const CodeOfConduct = () => {
  const params = useParams();
  const [store, { setPlayerById }] = useStore();
  const player = () => getPlayer(store.data, Number(params.playerId));
  const sub = () => player()?.subscription;
  const me = () => store.data?.id;
  const isGuardian = () => player()?.guardian && player().guardian === me();
  const isSelf = () => player()?.user === me() && !player()?.guardian;

  const [ticked, setTicked] = createSignal(false);
  const [saving, setSaving] = createSignal(false);
  const [celebrate, setCelebrate] = createSignal(false);
  const [error, setError] = createSignal("");
  let confirmation;

  const agree = async () => {
    setSaving(true);
    setError("");
    try {
      const response = await fetch("/api/code-of-conduct", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: JSON.stringify({ player_id: player().id }),
        credentials: "same-origin"
      });
      const data = await response.json().catch(() => null);
      if (!response.ok)
        throw new Error(data?.message || "Couldn't save that. Try again.");
      setCelebrate(true);
      setPlayerById(data);
      queueMicrotask(() => confirmation?.focus());
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const label = () =>
    isGuardian()
      ? `I have read this Code of Conduct with ${
          player().full_name
        }, and they understand and agree to follow it. I agree on their behalf.`
      : "I have read, understood and agree to follow this Code of Conduct.";

  return (
    <div class="mx-auto max-w-2xl pb-8">
      <Breadcrumbs
        icon={inboxStack}
        pageList={[
          { url: "/dashboard", name: "Dashboard" },
          { name: "Code of conduct" }
        ]}
      />
      <PageTitle title="Code of conduct" />
      <Switch>
        <Match when={!player()}>
          <p class="mt-2 text-base text-gray-700">
            Code of conduct for player {params.playerId} isn't available to you.
          </p>
        </Match>
        <Match when={!sub()?.is_active}>
          <p class="mt-2 text-base text-gray-700">
            Get this season's subscription first.{" "}
            <A
              href={`/subscription/${player().id}`}
              class="font-semibold text-field-indigo-500 underline"
            >
              Get subscription
            </A>
          </p>
        </Match>
        <Match when={sub()?.coc_agreed}>
          <div
            id="coc-agreed"
            ref={confirmation}
            tabindex="-1"
            class="mt-3 rounded-xl focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
          >
            <SuccessMoment
              celebrate={celebrate()}
              text={
                <>
                  {/* Agreed offline (bulk activation): a date, no name. */}
                  {sub().coc_agreed_by
                    ? `Agreed by ${sub().coc_agreed_by} on`
                    : "Agreed on"}{" "}
                  {displayDate(sub().coc_agreed_at)} for{" "}
                  <span class="whitespace-nowrap">{sub().season_name}.</span>
                </>
              }
            />
          </div>
          <details class="mt-4">
            <summary class="inline-flex min-h-[44px] cursor-pointer items-center font-semibold text-field-indigo-500">
              Show the code of conduct
            </summary>
            <Text />
          </details>
        </Match>
        <Match when={player()?.guardian && !isGuardian()}>
          <GuardianCard
            playerId={player().id}
            intro={sent =>
              `Your guardian agrees to this for you, after they sign your waiver. ${
                sent
                  ? "We emailed them a link."
                  : "Tap Send link and we'll email them."
              }`
            }
          />
        </Match>
        <Match
          when={
            player()?.is_minor &&
            (!player()?.guardian || player()?.user === store.data.id)
          }
        >
          <GuardianCard playerId={player().id} />
        </Match>
        <Match when={isGuardian() || isSelf()}>
          <p class="mt-1 text-sm text-gray-600">
            {[
              sub().season_name,
              `${displayDate(sub().start_date)} – ${displayDate(
                sub().end_date
              )}`,
              player().iu_id && `IU ID ${player().iu_id}`
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <p class="mt-3 rounded-xl bg-field-indigo-50 p-3 text-base text-field-indigo-700">
            Agree once a season. It covers how you treat others, safety, online
            conduct and, for coaches and captains, extra duties of care.
          </p>
          <div class="mt-4">
            <Text />
          </div>
          <label class="mt-6 flex min-h-[44px] cursor-pointer items-start gap-3 rounded-xl border border-gray-200 bg-white p-3 text-base text-gray-900">
            <input
              type="checkbox"
              class="mt-1 h-5 w-5 flex-none cursor-pointer rounded border-gray-300 text-field-indigo-500 focus:ring-2 focus:ring-field-indigo-500 focus:ring-offset-2"
              checked={ticked()}
              onChange={e => setTicked(e.currentTarget.checked)}
            />
            <span>{label()}</span>
          </label>
          <div class="mt-3">
            <ReasonButton
              label="I agree"
              busy={saving()}
              busyLabel="Saving…"
              reason={
                ticked() ? null : { kind: "timing", text: "Tick the box first" }
              }
              onClick={agree}
            />
          </div>
          <Show when={error()}>
            <p role="alert" class="mt-2 text-sm text-red-700">
              {error()}
            </p>
          </Show>
        </Match>
        <Match when={true}>
          <p class="mt-2 text-base text-gray-700">
            Only {player().full_name} can agree to their code of conduct.
          </p>
        </Match>
      </Switch>
    </div>
  );
};

export default CodeOfConduct;
