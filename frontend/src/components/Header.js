import { A, useLocation } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { chevronDown } from "solid-heroicons/solid";
import { createEffect, createSignal, For, on, onCleanup, Show } from "solid-js";

import { Hamburger, XMark } from "../icons";
import { useStore } from "../store";
import { assetURL, fetchUserData } from "../utils";
import Button from "./ui/Button";

const mainLinks = [
  ["/tournaments", "Tournaments"],
  ["/watch", "Watch"],
  ["/calendar", "Calendar"],
  ["/teams", "Teams"],
  ["/announcements", "Announcements"],
  ["/tickets", "Help"]
];
const moreLinks = [
  ["/series", "Series"],
  ["/elections", "Elections"],
  ["/committees", "Committees"],
  ["/national-teams", "National Teams"],
  ["/policy", "Policies"]
];
const linkBase =
  "flex min-h-[44px] w-full items-center py-2 rounded md:min-h-0 md:p-0";
const activeLink =
  "bg-transparent text-blue-700 dark:text-blue-500 underline underline-offset-8 font-bold decoration-2";
const inactiveLink =
  "text-gray-900 md:hover:bg-transparent md:border-0 md:hover:text-blue-700 dark:text-white md:dark:hover:text-blue-500 md:dark:hover:bg-transparent";

export default function Header() {
  const [store, { userFetchSuccess, userFetchFailure, authPending }] =
    useStore();
  const [hamburgerOpen, setHamburgerOpen] = createSignal(false);
  const location = useLocation();
  const [moreOpen, setMoreOpen] = createSignal(false);
  let moreButton;
  let skipFocusOpen = false;
  const moreActive = () =>
    moreLinks.some(
      ([href]) =>
        location.pathname === href || location.pathname.startsWith(`${href}/`)
    );
  createEffect(
    on(
      () => location.pathname,
      () => {
        setHamburgerOpen(false);
        setMoreOpen(false);
      },
      { defer: true }
    )
  );
  createEffect(() => {
    if (!moreOpen()) return;
    const onDown = e => {
      if (!e.target.closest("#nav-more-item")) setMoreOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    onCleanup(() => document.removeEventListener("pointerdown", onDown));
  });

  // const toggleTheme = () => {
  //   if (store.theme === "dark") setTheme("light");
  //   else setTheme("dark");
  // };

  fetchUserData(userFetchSuccess, userFetchFailure);

  return (
    <div>
      <nav class="border-gray-200 bg-gray-50 dark:border-gray-700 dark:bg-gray-800">
        <div class="mx-auto flex max-w-screen-xl flex-wrap items-center justify-between border-b border-gray-200 px-4 py-2 md:border-b-0 md:py-4">
          <A href="/" class="flex items-center">
            <img
              src={assetURL("logo-vertical.png")}
              class="mr-3 block h-8 dark:hidden"
              alt="India Ultimate Logo"
            />
            <img
              src={assetURL("white-logo-vertical.jpg")}
              class="mr-3 hidden h-8 rounded dark:block"
              alt="India Ultimate Logo"
            />
            <span class="self-center whitespace-nowrap text-2xl font-semibold dark:text-white">
              Hub
            </span>
          </A>
          <div class="flex items-center">
            {/* <button
              type="button"
              class="inline-flex h-12 w-12 items-center justify-center rounded-lg p-2 text-sm text-gray-500 hover:bg-gray-100 focus:outline-none dark:text-gray-400 dark:hover:bg-gray-700 dark:focus:ring-gray-600 md:hidden"
              onClick={toggleTheme}
            >
              <Show
                when={store.theme === "dark"}
                fallback={<Icon path={moon} style={{ width: "24px" }} />}
              >
                <Icon path={sun} style={{ width: "24px" }} />
              </Show>
            </button> */}
            <Show
              when={!authPending()}
              fallback={
                <span
                  id="header-auth-pending-mobile"
                  aria-hidden="true"
                  class="h-12 w-12 animate-pulse rounded-full border-8 border-transparent bg-gray-200 bg-clip-padding motion-reduce:animate-none dark:bg-gray-700 md:hidden"
                />
              }
            >
              <Show
                when={store.loggedIn}
                fallback={
                  <Button
                    id="header-login-mobile"
                    href="/login"
                    class="me-2 px-4 md:hidden"
                  >
                    Sign in
                  </Button>
                }
              >
                <A
                  href="/dashboard"
                  aria-label="My account"
                  class="inline-flex h-12 w-12 items-center justify-center rounded-lg p-2 text-sm text-gray-500 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 dark:text-gray-400 dark:focus-visible:ring-blue-800 md:hidden"
                >
                  <img
                    class="rounded-full"
                    src={
                      store?.data?.player?.profile_pic_url ||
                      "https://secure.gravatar.com/avatar/04d7b508acc28c747e55a9d1d81cdd4a?s=200&d=mm&r=r"
                    }
                    alt=""
                  />
                </A>
              </Show>
            </Show>
            <button
              type="button"
              class="inline-flex h-12 w-12 items-center justify-center rounded-lg p-2 text-sm text-gray-500 hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 dark:text-gray-400 dark:hover:bg-gray-700 dark:focus-visible:ring-blue-800 md:hidden"
              aria-controls="navbar-solid-bg"
              aria-expanded={hamburgerOpen()}
              onClick={() => setHamburgerOpen(!hamburgerOpen())}
            >
              <span class="sr-only">
                {hamburgerOpen() ? "Close main menu" : "Open main menu"}
              </span>
              <Show when={!hamburgerOpen()} fallback={<XMark />}>
                <Hamburger />
              </Show>
            </button>
          </div>
          <div
            id="navbar-solid-bg"
            class={clsx(
              "w-full md:block md:w-auto",
              !hamburgerOpen() && "hidden"
            )}
            onKeyDown={e => {
              if (e.key !== "Escape") return;
              if (moreOpen()) {
                setMoreOpen(false);
                skipFocusOpen = true;
                moreButton.focus();
                skipFocusOpen = false;
              } else setHamburgerOpen(false);
            }}
          >
            <ul class="mt-4 flex flex-col rounded-lg bg-gray-50 font-medium dark:border-gray-700 dark:bg-gray-800 md:mt-0 md:flex-row md:space-x-8 md:border-0 md:bg-transparent md:dark:bg-transparent">
              <For each={mainLinks}>
                {([href, label]) => (
                  <li class="flex items-center">
                    <A
                      href={href}
                      activeClass={clsx(linkBase, activeLink)}
                      inactiveClass={clsx(linkBase, inactiveLink)}
                      end={true}
                    >
                      {label}
                    </A>
                  </li>
                )}
              </For>
              <li
                id="nav-more-item"
                class="relative md:flex md:items-center"
                onFocusOut={e => {
                  if (!e.currentTarget.contains(e.relatedTarget))
                    setMoreOpen(false);
                }}
              >
                <button
                  type="button"
                  ref={moreButton}
                  class={clsx(
                    "hidden min-h-[44px] items-center gap-1 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 dark:focus-visible:ring-blue-800 md:flex md:min-h-0",
                    moreActive()
                      ? "font-bold text-blue-700 underline decoration-2 underline-offset-8 dark:text-blue-500"
                      : "text-gray-900 hover:text-blue-700 dark:text-white dark:hover:text-blue-500"
                  )}
                  aria-expanded={moreOpen()}
                  aria-controls="nav-more-menu"
                  onPointerDown={() => {
                    skipFocusOpen = true;
                  }}
                  onFocus={() => {
                    if (!skipFocusOpen) setMoreOpen(true);
                    skipFocusOpen = false;
                  }}
                  onClick={() => {
                    skipFocusOpen = false;
                    setMoreOpen(!moreOpen());
                  }}
                >
                  More
                  <Icon path={chevronDown} class="h-4 w-4" aria-hidden="true" />
                </button>
                <p class="mt-4 text-xs font-bold uppercase tracking-wider text-gray-500 dark:text-gray-400 md:hidden">
                  More
                </p>
                <ul
                  id="nav-more-menu"
                  class={clsx(
                    "md:absolute md:right-0 md:top-full md:z-10 md:mt-2 md:w-48 md:rounded-xl md:border md:border-gray-200 md:bg-white md:p-1.5 md:shadow-lg md:dark:border-gray-700 md:dark:bg-gray-800",
                    !moreOpen() && "md:hidden"
                  )}
                >
                  <For each={moreLinks}>
                    {([href, label]) => (
                      <li>
                        <A
                          href={href}
                          activeClass={clsx(
                            linkBase,
                            activeLink,
                            "md:px-3 md:py-2"
                          )}
                          inactiveClass={clsx(
                            linkBase,
                            inactiveLink,
                            "md:px-3 md:py-2 md:hover:bg-gray-50 md:dark:hover:bg-gray-700"
                          )}
                          end={true}
                        >
                          {label}
                        </A>
                      </li>
                    )}
                  </For>
                </ul>
              </li>
              <Show
                when={!authPending()}
                fallback={
                  <li class="mb-4 md:hidden" aria-hidden="true">
                    <span class="block h-10 py-2" />
                  </li>
                }
              >
                <li class="mb-4 md:hidden">
                  <A
                    href={store.loggedIn ? "/dashboard" : "/login"}
                    activeClass="block py-2 rounded bg-transparent text-blue-700 md:p-0 dark:text-blue-500 underline underline-offset-8 font-bold decoration-2"
                    inactiveClass="block py-2 text-gray-900 rounded md:hover:bg-transparent md:border-0 md:hover:text-blue-700 md:p-0 dark:text-white md:dark:hover:text-blue-500 md:dark:hover:bg-transparent"
                    end={true}
                  >
                    My account
                  </A>
                </li>
              </Show>
              <li>
                <Show
                  when={!authPending()}
                  fallback={
                    <span
                      id="header-auth-pending"
                      aria-hidden="true"
                      class="hidden h-9 w-9 animate-pulse rounded-full bg-gray-200 motion-reduce:animate-none dark:bg-gray-700 md:block"
                    />
                  }
                >
                  <Show
                    when={store.loggedIn}
                    fallback={
                      <Button
                        id="header-login"
                        href="/login"
                        class="me-2 max-md:hidden"
                      >
                        Sign in
                      </Button>
                    }
                  >
                    <A
                      href="/dashboard"
                      id="my-account"
                      aria-label="My account"
                      class="group relative hidden rounded-full py-2 pl-3 pr-4 text-gray-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 dark:text-white dark:focus-visible:ring-blue-800 md:block md:border-0 md:p-0 md:hover:text-blue-700 md:dark:hover:text-blue-500"
                    >
                      <img
                        class="rounded-full"
                        style={{ width: "36px" }}
                        src={
                          store?.data?.player?.profile_pic_url ||
                          "https://secure.gravatar.com/avatar/04d7b508acc28c747e55a9d1d81cdd4a?s=200&d=mm&r=r"
                        }
                        alt=""
                      />
                      <span
                        aria-hidden="true"
                        class="pointer-events-none absolute right-0 top-full z-10 mt-2 whitespace-nowrap rounded-lg bg-gray-900 px-3 py-2 text-sm font-medium text-white opacity-0 shadow-sm transition-opacity duration-200 group-hover:opacity-100 group-focus-visible:opacity-100 motion-reduce:transition-none dark:bg-gray-700"
                      >
                        My account
                      </span>
                    </A>
                  </Show>
                </Show>
              </li>
              {/* <li>
                <button
                  type="button"
                  class="hidden rounded py-2 pl-3 pr-4 text-gray-900 focus:outline-none dark:text-white md:block md:border-0 md:p-0 md:hover:text-blue-700 md:dark:hover:text-blue-500"
                  onClick={toggleTheme}
                >
                  <Show
                    when={store.theme === "dark"}
                    fallback={<Icon path={moon} style={{ width: "24px" }} />}
                  >
                    <Icon path={sun} style={{ width: "24px" }} />
                  </Show>
                </button>
              </li> */}
            </ul>
          </div>
        </div>
      </nav>
    </div>
  );
}
