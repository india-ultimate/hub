import { useParams } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { arrowUpTray, checkCircle } from "solid-heroicons/outline";
import {
  createResource,
  createSignal,
  For,
  Match,
  Show,
  Switch
} from "solid-js";

import { Bar, Loading } from "../../skeletons/primitives";
import { fileSize } from "../../uploads";
import { getCookie } from "../../utils";
import Error from "../alerts/Error";
import Button from "../ui/Button";
import Card from "../ui/Card";
import DiscSpinner from "../ui/DiscSpinner";
import PageTitle from "../ui/PageTitle";
import SuccessMoment from "../ui/SuccessMoment";

// The one-time link an AI agent hands out. The same address takes the
// files, from here or from curl.
const linkUrl = token => `/mcp/upload/${encodeURIComponent(token)}`;

const loadLink = async token => {
  try {
    const response = await fetch(linkUrl(token), {
      headers: { Accept: "application/json" },
      credentials: "same-origin"
    });
    const body = await response.json();
    return body.ok ? { link: body } : { problem: body.message };
  } catch {
    return { problem: "We couldn't load this link. Please try again." };
  }
};

const size = fileSize;

// The real input covers the box, so clicking and dropping both work.
const DropZone = props => {
  const [over, setOver] = createSignal(false);
  return (
    <div class="mb-4">
      <span
        id={`${props.field.name}-label`}
        class="mb-1.5 block text-sm font-semibold text-gray-900"
      >
        {props.field.label}
      </span>
      <div
        class="relative flex flex-col items-center gap-1 rounded-xl border-2 px-4 py-5 text-center transition duration-150 ease-out has-[input:focus-visible]:ring-2 has-[input:focus-visible]:ring-field-indigo-500 has-[input:focus-visible]:ring-offset-2"
        classList={{
          "border-dashed border-gray-300 bg-white hover:border-gray-400":
            !props.file && !over(),
          "border-field-indigo-500 bg-field-indigo-50": props.file || over()
        }}
      >
        <input
          type="file"
          name={props.field.name}
          accept={props.field.accept}
          required
          aria-labelledby={`${props.field.name}-label`}
          aria-describedby={`${props.field.name}-hint`}
          class="absolute inset-0 h-full w-full cursor-pointer opacity-0"
          onChange={e => props.onPick(e.currentTarget.files[0])}
          onDragEnter={() => setOver(true)}
          onDragLeave={() => setOver(false)}
          onDrop={() => setOver(false)}
        />
        <Icon
          path={props.file ? checkCircle : arrowUpTray}
          class="h-7 w-7 text-field-indigo-500"
          aria-hidden="true"
        />
        <Show
          when={props.file}
          fallback={
            <span class="text-gray-900">
              <span class="font-semibold text-field-indigo-500">
                Choose a file
              </span>{" "}
              or drag it here
            </span>
          }
        >
          <span class="break-all font-semibold text-gray-900">
            {props.file.name} · {size(props.file.size)}
          </span>
        </Show>
        <span id={`${props.field.name}-hint`} class="text-sm text-gray-600">
          {props.field.hint}, up to {size(props.maxBytes)}
        </span>
      </div>
    </div>
  );
};

const UploadPage = () => {
  const params = useParams();
  const [loaded] = createResource(() => params.token, loadLink);
  const [files, setFiles] = createSignal({});
  const [sending, setSending] = createSignal(false);
  const [error, setError] = createSignal("");
  const [done, setDone] = createSignal("");

  // Back to this page through the login, as the link's owner.
  const [switchError, setSwitchError] = createSignal("");
  const switchAccount = async () => {
    setSwitchError("");
    const response = await fetch("/api/logout", {
      method: "POST",
      headers: { "X-CSRFToken": getCookie("csrftoken") },
      credentials: "same-origin"
    }).catch(() => null);
    if (!response?.ok) {
      setSwitchError("We couldn't sign you out. Please try again.");
      return;
    }
    window.location = `/login?redirect=${encodeURIComponent(
      `/upload/${params.token}`
    )}`;
  };

  const pick = (name, file) => {
    setError("");
    setFiles({ ...files(), [name]: file });
  };

  const send = async (event, link) => {
    event.preventDefault();
    const big = Object.values(files()).find(f => f && f.size > link.max_bytes);
    if (big) {
      setError(
        `${big.name} is over ${size(link.max_bytes)}. Pick a smaller file.`
      );
      return;
    }
    setError("");
    setSending(true);
    try {
      const response = await fetch(linkUrl(params.token), {
        method: "POST",
        body: new FormData(event.currentTarget),
        credentials: "same-origin"
      });
      const body = await response
        .json()
        .catch(() => ({ message: "Something went wrong. Try again." }));
      if (body.ok) setDone(body.message);
      else setError(body.message);
    } catch {
      setError("We couldn't reach Hub. Check your connection and try again.");
    }
    setSending(false);
  };

  return (
    <div class="mx-auto max-w-md py-6 sm:py-10">
      <Switch>
        <Match when={loaded.loading}>
          <Loading label="Loading upload link">
            <Bar class="h-8 w-56" />
            <Bar class="mt-5 h-48 w-full !rounded-2xl" />
          </Loading>
        </Match>
        <Match when={loaded()?.problem}>
          <PageTitle title="Can't upload" tone="saffron" quiet />
          <Error text={loaded().problem} />
        </Match>
        <Match when={done()}>
          <PageTitle title="Uploaded" />
          <SuccessMoment celebrate text={done()} />
          <p class="mt-3 text-sm text-gray-600">
            You can close this tab and go back to your chat.
          </p>
        </Match>
        <Match when={loaded()?.link && !loaded().link.mine}>
          <PageTitle title="This link is for someone else" />
          <p class="-mt-3 mb-5 text-gray-700">
            It belongs to <strong>{loaded().link.sign_in_as}</strong>. Sign in
            as them to upload.
          </p>
          <Button onClick={switchAccount} class="w-full">
            Sign out and switch account
          </Button>
          <Show when={switchError()}>
            <div class="mt-4">
              <Error text={switchError()} />
            </div>
          </Show>
        </Match>
        <Match when={loaded()?.link}>
          {link => (
            <>
              <PageTitle
                title={`Upload your ${link().what}`}
                sub="This link works once and only for the next 15 minutes."
              />
              <Card as="form" onSubmit={e => send(e, link())}>
                <For each={link().fields}>
                  {field => (
                    <DropZone
                      field={field}
                      file={files()[field.name]}
                      maxBytes={link().max_bytes}
                      onPick={file => pick(field.name, file)}
                    />
                  )}
                </For>
                <Button
                  type="submit"
                  disabled={sending()}
                  aria-busy={sending()}
                  class="w-full"
                >
                  <Show when={sending()} fallback="Upload">
                    <DiscSpinner />
                    Uploading…
                  </Show>
                </Button>
                <Show when={error()}>
                  <div class="mt-4">
                    <Error text={error()} />
                  </div>
                </Show>
              </Card>
            </>
          )}
        </Match>
      </Switch>
    </div>
  );
};

export default UploadPage;
