import { useParams, useSearchParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowDownTray } from "solid-heroicons/outline";
import {
  createSignal,
  For,
  Match,
  onCleanup,
  onMount,
  Show,
  Switch
} from "solid-js";

import { dateRange, ink, tint } from "../../homeTones";
import { count as number, focusRing, LINKS, percent } from "../../partners";
import {
  fetchPartnerReport,
  fetchSharedPartnerReport,
  makePartnerShareLink,
  partnerReportCsvUrl,
  sharedPartnerReportCsvUrl,
  turnOffPartnerShareLink
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { selectClass, table } from "../../ui";
import Button from "../ui/Button";
import Card from "../ui/Card";
import EmptyState from "../ui/EmptyState";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";

const PERIODS = [
  ["season", "This season"],
  ["30d", "Last 30 days"],
  ["all", "All time"]
];

const HOW_WE_COUNT =
  "A visit is one device opening any of the event's pages, once per day. Bots are left out. Clicks are taps on the partner's logo or buttons. Nothing is tied to a person.";

const chip = selected =>
  clsx(
    "inline-flex min-h-[44px] items-center rounded-full px-4 text-sm font-bold transition duration-150 ease-out motion-reduce:transition-none",
    focusRing,
    selected
      ? "bg-field-indigo-500 text-white"
      : "bg-gray-100 text-gray-800 hover:bg-gray-200"
  );

const Change = props => (
  <Show when={props.value != null}>
    <span class="mt-1 block text-xs font-bold">
      {props.value >= 0 ? "▲ Up" : "▼ Down"} {percent(Math.abs(props.value), 0)}{" "}
      on {props.against}
    </span>
  </Show>
);

const TILES = ["indigo", "green", "saffron", "peacock"];

const Totals = props => (
  <dl class="grid grid-cols-2 gap-2 md:grid-cols-4 md:gap-3">
    <For
      each={[
        ["Events", number(props.totals.events)],
        [
          "Page visits",
          number(props.totals.visits),
          props.totals.visits_change
        ],
        [
          "Clicks (taps)",
          number(props.totals.clicks),
          props.totals.clicks_change
        ],
        ["Click rate", percent(props.totals.rate)]
      ]}
    >
      {([label, value, change], i) => (
        <div class={clsx("min-w-0 rounded-2xl p-3 md:p-4", tint[TILES[i()]])}>
          <dt class={clsx("text-xs font-bold md:text-sm", ink[TILES[i()]])}>
            {label}
          </dt>
          <dd
            class={clsx(
              "mt-0.5 font-display text-2xl font-extrabold tabular-nums md:text-3xl",
              ink[TILES[i()]]
            )}
          >
            {value}
            <Change value={change} against={props.against} />
          </dd>
        </div>
      )}
    </For>
  </dl>
);

const ClickSplit = props => {
  const kinds = () =>
    Object.keys(LINKS).filter(kind => (props.links[kind] ?? 0) > 0);
  const most = () => Math.max(1, ...kinds().map(kind => props.links[kind]));
  return (
    <Show when={kinds().length}>
      <Card>
        <h2 class="font-display text-lg font-extrabold text-gray-900">
          Where the clicks went
        </h2>
        <ul class="mt-3 space-y-3">
          <For each={kinds()}>
            {kind => (
              <li class="grid grid-cols-[6rem_1fr_3.5rem] items-center gap-3 text-sm font-semibold text-gray-900">
                <span>{LINKS[kind].label}</span>
                <span class="h-3 overflow-hidden rounded-full bg-gray-100">
                  <span
                    class="block h-full origin-left rounded-full bg-field-indigo-500"
                    style={{
                      transform: `scaleX(${props.links[kind] / most()})`
                    }}
                  />
                </span>
                <span class="text-right font-display tabular-nums">
                  {number(props.links[kind])}
                </span>
              </li>
            )}
          </For>
        </ul>
      </Card>
    </Show>
  );
};

const Rows = props => (
  <>
    <ul class="space-y-3 md:hidden">
      <For each={props.rows}>
        {row => (
          <Card as="li">
            <p class="font-bold text-gray-900">
              {props.manyPartners ? row.partner : row.event}
            </p>
            <p class="text-sm text-gray-600">
              {row.role} · <Show when={props.manyPartners}>{row.event} · </Show>
              {dateRange(row.start_date, row.end_date)}
            </p>
            <p class="mt-2 text-sm tabular-nums text-gray-900">
              {number(row.visits)} visits · {number(row.clicks)} clicks ·{" "}
              {percent(row.rate)}
            </p>
          </Card>
        )}
      </For>
    </ul>
    <div class={`hidden md:block ${table.wrap}`}>
      <table class={`${table.table} tabular-nums`}>
        <thead class="bg-gray-50 text-xs font-semibold uppercase tracking-wider text-gray-600">
          <tr>
            <th scope="col" class="px-4 py-3">
              Event
            </th>
            <th scope="col" class="px-4 py-3">
              Dates
            </th>
            <Show when={props.manyPartners}>
              <th scope="col" class="px-4 py-3">
                Partner
              </th>
            </Show>
            <th scope="col" class="px-4 py-3">
              Role
            </th>
            <th scope="col" class="px-4 py-3 text-right">
              Visits
            </th>
            <th scope="col" class="px-4 py-3 text-right">
              Clicks
            </th>
            <th scope="col" class="px-4 py-3 text-right">
              Rate
            </th>
          </tr>
        </thead>
        <tbody class={table.body}>
          <For each={props.rows}>
            {row => (
              <tr>
                <td class="min-w-[11rem] px-4 py-3 font-semibold text-gray-900">
                  {row.event}
                </td>
                <td class="whitespace-nowrap px-4 py-3">
                  {dateRange(row.start_date, row.end_date)}
                </td>
                <Show when={props.manyPartners}>
                  <td class="px-4 py-3">{row.partner}</td>
                </Show>
                <td class="px-4 py-3">{row.role}</td>
                <td class="px-4 py-3 text-right">{number(row.visits)}</td>
                <td class="px-4 py-3 text-right">{number(row.clicks)}</td>
                <td class="px-4 py-3 text-right">{percent(row.rate)}</td>
              </tr>
            )}
          </For>
        </tbody>
      </table>
    </div>
  </>
);

const ShareBox = props => {
  const queryClient = useQueryClient();
  const [copied, setCopied] = createSignal(false);
  const [confirming, setConfirming] = createSignal(false);
  const [error, setError] = createSignal("");
  const full = () => `${window.location.origin}${props.url}`;
  const refresh = () => {
    setError("");
    setConfirming(false);
    queryClient.invalidateQueries({ queryKey: ["partner-report"] });
  };
  const make = createMutation({
    mutationFn: fresh => makePartnerShareLink({ slug: props.slug, fresh }),
    onSuccess: refresh,
    onError: e => setError(e.message)
  });
  const off = createMutation({
    mutationFn: () => turnOffPartnerShareLink(props.slug),
    onSuccess: refresh,
    onError: e => setError(e.message)
  });
  let timer;
  onCleanup(() => clearTimeout(timer));
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(full());
      setCopied(true);
      clearTimeout(timer);
      timer = setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Couldn't copy. Select the link and copy it yourself.");
    }
  };

  return (
    <Card>
      <h2 class="font-display text-lg font-extrabold text-gray-900">
        Share with the partner
      </h2>
      <Show
        when={props.url}
        fallback={
          <>
            <p class="mt-1 text-sm text-gray-600">
              A private link shows {props.name}'s numbers to anyone who has it.
              No login needed.
            </p>
            <Button
              class="mt-3"
              onClick={() => make.mutate(false)}
              disabled={make.isLoading}
            >
              Make a share link
            </Button>
          </>
        }
      >
        <p class="mt-1 text-sm text-gray-600">
          Anyone with this link can see {props.name}'s numbers. No login needed.
          <Show when={!props.canMake}>
            {" "}
            {props.name} is at other tournaments too, so only IU staff can make
            its links.
          </Show>
        </p>
        <label class="sr-only" for="share-link">
          Share link
        </label>
        <div class="mt-3 flex flex-col gap-2 sm:flex-row">
          <input
            id="share-link"
            readOnly
            value={full()}
            onFocus={e => e.currentTarget.select()}
            class={`${selectClass} font-mono !text-xs`}
          />
          <Button onClick={copy}>
            <span aria-live="polite">{copied() ? "Copied" : "Copy"}</span>
          </Button>
        </div>
        <div class="mt-3 flex flex-wrap items-center gap-2">
          <Show
            when={confirming()}
            fallback={
              <>
                <Show when={props.canMake}>
                  <Button variant="ghost" onClick={() => setConfirming(true)}>
                    Make a new link
                  </Button>
                </Show>
                <Button
                  variant="ghost"
                  onClick={() => off.mutate()}
                  disabled={off.isLoading}
                >
                  Turn off
                </Button>
              </>
            }
          >
            <span class="text-sm text-gray-900">
              The old link will stop working.
            </span>
            <Button onClick={() => make.mutate(true)} disabled={make.isLoading}>
              Yes, make a new link
            </Button>
            <Button variant="ghost" onClick={() => setConfirming(false)}>
              Keep the old one
            </Button>
          </Show>
        </div>
      </Show>
      <Show when={error()}>
        <p role="alert" class="mt-2 text-sm text-red-700">
          {error()}
        </p>
      </Show>
    </Card>
  );
};

const PartnerReport = props => {
  const routeParams = useParams();
  const [params, setParams] = useSearchParams();
  const period = () =>
    PERIODS.some(([value]) => value === params.period)
      ? params.period
      : "season";
  const filters = () =>
    props.shared
      ? { token: routeParams.token, period: period() }
      : {
          period: period(),
          partner: params.partner || null,
          tournament: params.tournament ? Number(params.tournament) : null
        };
  const query = createQuery(
    () => ["partner-report", props.shared ? "shared" : "mine", filters()],
    () =>
      props.shared
        ? fetchSharedPartnerReport(filters())
        : fetchPartnerReport(filters()),
    { keepPreviousData: true, retry: false }
  );
  const data = () => query.data;
  const csv = () =>
    props.shared
      ? sharedPartnerReportCsvUrl(filters())
      : partnerReportCsvUrl(filters());
  const unlisted = () =>
    !props.shared &&
    Boolean(params.tournament) &&
    !data()?.choices?.tournaments.some(
      choice => String(choice.id) === params.tournament
    );
  const narrowed = () =>
    period() !== "all" ||
    (!props.shared && Boolean(params.partner || params.tournament));
  const against = () =>
    period() === "30d" ? "the 30 days before" : "last season";

  onMount(() => {
    if (!props.shared) return;
    const robots = document.createElement("meta");
    robots.name = "robots";
    robots.content = "noindex";
    document.head.append(robots);
    onCleanup(() => robots.remove());
  });

  return (
    <div class="mx-auto max-w-6xl space-y-5 pb-24">
      <Switch>
        <Match when={props.shared && query.error?.status === 404}>
          <EmptyState
            title="This link no longer works"
            body="Ask the organisers for a new one."
          />
        </Match>
        <Match when={query.isError}>
          <LoadError
            illustrated
            message="The partner numbers could not be loaded. Please try again in a moment."
            onRetry={() => query.refetch()}
          />
        </Match>
        <Match when={!data()}>
          <Loading label="Loading partner numbers">
            <Bar class="h-8 w-64 md:h-9" />
            <Bar class="mt-5 h-11 w-full !rounded-xl" />
            <Bar class="mt-5 h-72 w-full !rounded-2xl" />
          </Loading>
        </Match>
        <Match when={data()}>
          <div class="flex items-center gap-4">
            <Show when={data().header?.logo}>
              <div class="flex h-16 w-28 shrink-0 items-center justify-center rounded-2xl border border-gray-200 bg-white p-2">
                <img
                  src={data().header.logo}
                  alt=""
                  class="max-h-12 max-w-full object-contain"
                />
              </div>
            </Show>
            <div class="min-w-0 flex-1">
              <PageTitle
                tone="saffron"
                quiet
                title={data().header?.name ?? "Partner reports"}
                sub={
                  data().header
                    ? `${data().header.roles.join(", ") || "Partner"} at ${data().header.events} ${data().header.events === 1 ? "event" : "events"}`
                    : "Page visits and partner clicks on the tournaments you run"
                }
              />
            </div>
          </div>
          <div class="flex flex-col gap-3 lg:flex-row lg:items-center">
            <Show when={!props.shared && data().choices}>
              <label class="sr-only" for="partner-filter">
                Partner
              </label>
              <select
                id="partner-filter"
                class={`${selectClass} lg:!w-auto`}
                value={params.partner ?? ""}
                onChange={e =>
                  setParams({ partner: e.currentTarget.value || null })
                }
              >
                <option value="">All partners</option>
                <For each={data().choices.partners}>
                  {choice => (
                    <option
                      value={choice.slug}
                      selected={params.partner === choice.slug}
                    >
                      {choice.name}
                    </option>
                  )}
                </For>
              </select>
              <label class="sr-only" for="tournament-filter">
                Tournament
              </label>
              <select
                id="tournament-filter"
                class={`${selectClass} lg:!w-auto`}
                value={params.tournament ?? ""}
                onChange={e =>
                  setParams({ tournament: e.currentTarget.value || null })
                }
              >
                <option value="">All tournaments</option>
                <Show when={unlisted()}>
                  <option value={params.tournament} selected>
                    This tournament
                  </option>
                </Show>
                <For each={data().choices.tournaments}>
                  {choice => (
                    <option
                      value={choice.id}
                      selected={params.tournament === String(choice.id)}
                    >
                      {choice.title}
                    </option>
                  )}
                </For>
              </select>
            </Show>
            <div class="flex flex-wrap gap-2" role="group" aria-label="Period">
              <For each={PERIODS}>
                {([value, label]) => (
                  <button
                    type="button"
                    class={chip(period() === value)}
                    aria-pressed={period() === value}
                    onClick={() =>
                      setParams({ period: value === "season" ? null : value })
                    }
                  >
                    {label}
                  </button>
                )}
              </For>
            </div>
            <div class="lg:ml-auto">
              <Button as="a" variant="ghost" href={csv()}>
                <Icon path={arrowDownTray} class="h-5 w-5" aria-hidden="true" />
                Export CSV
              </Button>
            </div>
          </div>
          <div
            aria-busy={query.isFetching && query.isPreviousData}
            class={clsx(
              "space-y-5 transition-opacity duration-150 motion-reduce:transition-none",
              query.isFetching && query.isPreviousData && "opacity-60"
            )}
          >
            <Show
              when={data().rows.length}
              fallback={
                <Show
                  when={narrowed()}
                  fallback={
                    <EmptyState
                      title="No partner numbers yet"
                      body="Partners show up here once they're added to a tournament."
                    />
                  }
                >
                  <EmptyState
                    title={
                      unlisted()
                        ? "No numbers for this tournament"
                        : "No numbers for this view"
                    }
                    body={
                      unlisted()
                        ? "Partners added to it in the tournament manager show here."
                        : "Try All time, or clear the filters."
                    }
                    action={
                      <Button
                        variant="ghost"
                        onClick={() =>
                          setParams({
                            period: "all",
                            partner: null,
                            tournament: null
                          })
                        }
                      >
                        Show everything
                      </Button>
                    }
                  />
                </Show>
              }
            >
              <Totals totals={data().totals} against={against()} />
              <div
                class={clsx(
                  "grid gap-5",
                  data().header &&
                    (data().share ||
                      Object.values(data().links).some(Boolean)) &&
                    "lg:grid-cols-[1.4fr_1fr]"
                )}
              >
                <section aria-labelledby="by-event" class="min-w-0 space-y-3">
                  <h2
                    id="by-event"
                    class="font-display text-lg font-extrabold text-gray-900"
                  >
                    By event
                  </h2>
                  <Rows rows={data().rows} manyPartners={!data().header} />
                </section>
                <div class={clsx("space-y-5", !data().header && "lg:max-w-xl")}>
                  <ClickSplit links={data().links} />
                  <Show when={data().share && data().header}>
                    <ShareBox
                      slug={params.partner}
                      name={data().header.name}
                      url={data().share.url}
                      canMake={data().share.can_make}
                    />
                  </Show>
                </div>
              </div>
            </Show>
          </div>
          <p class="text-sm text-gray-600">
            <span class="font-bold text-gray-900">How we count:</span>{" "}
            {HOW_WE_COUNT} Partner links carry utm_source=indiaultimate_hub, so
            these visits also show in the partner's own analytics.
          </p>
        </Match>
      </Switch>
    </div>
  );
};

export default PartnerReport;
