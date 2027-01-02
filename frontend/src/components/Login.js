import {
  get,
  parseRequestOptionsFromJSON,
  supported
} from "@github/webauthn-json/browser-ponyfill";
import { useNavigate } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { eye, eyeSlash, fingerPrint, home } from "solid-heroicons/solid";
import { createEffect, createSignal, Show } from "solid-js";

import { useStore } from "../store";
import { getCookie } from "../utils";
import Error from "./alerts/Error";
import Info from "./alerts/Info";
import Success from "./alerts/Success";
import Warning from "./alerts/Warning";
import Breadcrumbs from "./Breadcrumbs";
import PendingBar from "./PendingBar";
import PillTabs from "./tabs/PillTabs";
import TextInput from "./TextInput";
import Button from "./ui/Button";
import DiscSpinner from "./ui/DiscSpinner";
import PageTitle from "./ui/PageTitle";

const finishLogin = (navigate, redirect) => {
  const isSafe =
    redirect && redirect.startsWith("/") && !redirect.startsWith("//");
  if (isSafe && redirect.startsWith("/o/")) {
    window.location.assign(redirect);
  } else {
    navigate(isSafe ? redirect : "/dashboard", { replace: true });
  }
};

const PasswordLogin = props => {
  const csrftoken = getCookie("csrftoken");
  const [username, setUsername] = createSignal("");
  const [password, setPassword] = createSignal("");
  const [store, { setLoggedIn, setData }] = useStore();
  const [showPassword, setShowPassword] = createSignal(false);

  createEffect(() => {
    const redirect = new URL(window.location.href).searchParams.get("redirect");

    if (store.loggedIn) {
      finishLogin(useNavigate(), redirect);
    }
  });

  const login = async e => {
    e.preventDefault();
    const response = await fetch("/api/login", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrftoken
      },
      body: JSON.stringify({
        username: username()?.trim(),
        password: password()
      })
    });

    if (response.ok) {
      const data = await response.json();
      setData(data);
      setLoggedIn(true);
    } else {
      setLoggedIn(false);
      try {
        const data = await response.json();
        props.setStatus(`Login failed with error: ${data.message}`);
      } catch {
        props.setStatus(
          `Login failed with error: ${response.statusText} (${response.status})`
        );
      }
    }
  };
  return (
    <form onSubmit={login} class="grid gap-4">
      <TextInput
        padding
        required
        name="email"
        label="Email"
        type="email"
        autoComplete="username"
        placeholder="johndoe@gmail.com"
        value={username()}
        onInput={e => setUsername(e.currentTarget.value)}
      />
      <div class="relative">
        <TextInput
          padding
          name="current-password"
          label="Password"
          autoComplete="current-password"
          class="[&_input]:pr-14"
          placeholder="Password"
          type={showPassword() ? "text" : "password"}
          required
          value={password()}
          onInput={e => setPassword(e.currentTarget.value)}
        />
        <div class="absolute right-0 top-7 flex h-12 items-center md:h-14">
          <input
            class="peer sr-only"
            id="toggle"
            type="checkbox"
            onClick={() => setShowPassword(prevValue => !prevValue)}
          />
          <label
            class="flex h-11 w-11 cursor-pointer items-center justify-center rounded-xl text-gray-600 hover:text-gray-900 peer-focus-visible:ring-2 peer-focus-visible:ring-field-indigo-500 peer-focus-visible:ring-offset-2"
            for="toggle"
          >
            <Icon path={showPassword() ? eyeSlash : eye} class="h-5 w-5" />
            <span class="sr-only">Show password</span>
          </label>
        </div>
      </div>
      <Button type="submit" class="w-full">
        Sign in
      </Button>
      <Warning>
        Use this only if the email code or passkey doesn't work. Your Ultimate
        Central login won't work here.
      </Warning>
    </form>
  );
};

const SendEmailOTP = props => {
  const csrftoken = getCookie("csrftoken");
  const [email, setEmail] = createSignal("");
  const [otp, setOtp] = createSignal("");
  const [checkSpam, setCheckSpam] = createSignal(false);
  const [loading, setLoading] = createSignal(false);
  const [otpData, setOtpData] = createSignal();
  const [store, { setLoggedIn, setData }] = useStore();
  const [enableRetry, setEnableRetry] = createSignal(false);

  createEffect(() => {
    const redirect = new URL(window.location.href).searchParams.get("redirect");

    if (store.loggedIn) {
      finishLogin(useNavigate(), redirect);
    }
  });

  let url = new URL(window.location);
  url.pathname = "/email-otp";

  const sendOTPEmail = async e => {
    e.preventDefault();
    setLoading(true);

    const response = await fetch("/api/send-otp", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrftoken
      },
      body: JSON.stringify({
        email: email()?.trim().toLowerCase()
      })
    });

    if (response.ok) {
      props.setStatus(
        `We sent a code to ${email()?.trim().toLowerCase()}.`,
        "success"
      );
      const data = await response.json();
      setOtpData(data);
      setCheckSpam(true);
      setEnableRetry(false);
      setTimeout(() => setEnableRetry(true), 10000);
    } else {
      try {
        const data = await response.json();
        props.setStatus(
          data.message || "Something went wrong. Please try again."
        );
      } catch {
        props.setStatus(
          `OTP sending failed with error: ${response.statusText} (${response.status})`
        );
      }
    }
    setLoading(false);
  };

  const validateOTP = async e => {
    e.preventDefault();

    const response = await fetch("/api/otp-login", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrftoken
      },
      body: JSON.stringify({
        email: email()?.trim(),
        otp: otp()?.trim(),
        ...otpData()
      })
    });

    if (response.ok) {
      const data = await response.json();
      setData(data);
      setLoggedIn(true);
    } else {
      setLoggedIn(false);
      try {
        const data = await response.json();
        props.setStatus(
          data.message || "Something went wrong. Please try again."
        );
      } catch {
        props.setStatus(
          `Login failed with error: ${response.statusText} (${response.status})`
        );
      }
    }
  };

  const resetEmail = async e => {
    e.preventDefault();

    setEmail("");
    setCheckSpam(false);
    setOtpData();
    props.setStatus("");
  };

  return (
    <div class="grid gap-4">
      <TextInput
        padding
        required
        name="otp-email"
        label="Email"
        placeholder="you@example.com"
        type="email"
        autoComplete="email"
        value={email()}
        disabled={otpData()}
        onInput={e => setEmail(e.currentTarget.value)}
      />
      <Show when={otpData()}>
        <TextInput
          padding
          required
          name="email-otp-number"
          label="Verification code"
          placeholder="6-digit code"
          value={otp()}
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="\d{6}"
          onInput={e => setOtp(e.currentTarget.value)}
        />
      </Show>

      <Show
        when={otpData()}
        fallback={
          <Button
            id="send-otp-button"
            onClick={sendOTPEmail}
            disabled={loading()}
            class="w-full"
          >
            <Show when={loading()} fallback={"Send code"}>
              <DiscSpinner />
              <span class="sr-only">Sending code</span>
            </Show>
          </Button>
        }
      >
        <Button id="validate-otp-button" onClick={validateOTP} class="w-full">
          Sign in
        </Button>
        <div class="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span class="text-gray-600">Didn't get the code?</span>
          <Button
            variant="ghost"
            size="sm"
            disabled={!enableRetry() || loading()}
            onClick={sendOTPEmail}
          >
            <Show when={loading()} fallback={"Resend code"}>
              <DiscSpinner />
              <span class="sr-only">Sending code</span>
            </Show>
          </Button>
        </div>
        <button
          class="min-h-[44px] text-sm font-semibold text-field-indigo-500 underline"
          onClick={resetEmail}
        >
          Wrong email? Edit it
        </button>
      </Show>

      <Show when={checkSpam()}>
        <Info text='Check your Junk folder if the email is not in your inbox. Look for "Sign in to India Ultimate Hub".' />
      </Show>
    </div>
  );
};

const PasskeyLogin = props => {
  const csrftoken = getCookie("csrftoken");
  const [loading, setLoading] = createSignal(false);
  const [store, { setLoggedIn, setData }] = useStore();

  createEffect(() => {
    const redirect = new URL(window.location.href).searchParams.get("redirect");

    if (store.loggedIn) {
      finishLogin(useNavigate(), redirect);
    }
  });

  let url = new URL(window.location);
  url.pathname = "/passkey";

  const loginWithPasskey = async e => {
    e.preventDefault();
    setLoading(true);

    const loginOptions = await fetch("/api/passkey/login/start", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrftoken
      }
    });

    if (loginOptions.ok) {
      const data = await loginOptions.json();

      const credential = await get(
        parseRequestOptionsFromJSON(JSON.parse(data["passkey_response"]))
      );

      const loginResponse = await fetch("/api/passkey/login/finish", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: JSON.stringify({ passkey_request: JSON.stringify(credential) })
      });

      if (loginResponse.ok) {
        const data = await loginResponse.json();
        setData(data);
        setLoggedIn(true);
      } else {
        setLoggedIn(false);
        try {
          const data = await loginResponse.json();
          props.setStatus(`Login failed with error: ${data.message}`);
        } catch {
          props.setStatus(
            `Login failed with error: ${loginResponse.statusText} (${loginResponse.status})`
          );
        }
      }
    } else {
      try {
        const data = await loginOptions.json();
        props.setStatus(
          `Passkey initializing failed with error: ${data.message}`
        );
      } catch {
        props.setStatus(
          `Passkey initializing failed with error: ${loginOptions.statusText} (${loginOptions.status})`
        );
      }
    }
    setLoading(false);
  };

  return (
    <div class="grid gap-4">
      <Button
        id="passkey-login-button"
        onClick={loginWithPasskey}
        disabled={loading() || !supported()}
        class="w-full"
      >
        <Show
          when={supported()}
          fallback={"Not supported for this device/browser"}
        >
          <Show
            when={loading()}
            fallback={
              <>
                <span>Use your passkey</span>
                <Icon class="h-6 w-6" path={fingerPrint} />
              </>
            }
          >
            <DiscSpinner />
            <span class="sr-only">Checking passkey</span>
          </Show>
        </Show>
      </Button>
      <Info text="For accounts that turned on One-Tap login for this device. To turn it on, sign in with an email code, then open Dashboard, User actions and choose Enable One-Tap Login." />
    </div>
  );
};

const Login = () => {
  const [status, setStatusText] = createSignal("");
  const [tone, setTone] = createSignal("error");
  const setStatus = (text, kind = "error") => {
    setStatusText(text);
    setTone(kind);
  };
  const [activeTab, setActiveTab] = createSignal("email-otp");
  const [store, { authPending }] = useStore();

  const signInFailed = window.localStorage.getItem("emailSignInFailed");
  if (signInFailed) {
    setStatus(signInFailed);
    window.localStorage.removeItem("emailSignInFailed");
  }

  createEffect(() => {
    if (store.loggedIn) {
      const navigate = useNavigate();
      navigate("/dashboard", { replace: true });
    }
  });

  return (
    <>
      <Breadcrumbs
        icon={home}
        pageList={[{ url: "/", name: "Home" }, { name: "Sign in" }]}
      />

      <Show
        when={!authPending()}
        fallback={<PendingBar label="Checking who is signed in" />}
      >
        <div class="mx-auto mt-4 w-full max-w-md rounded-2xl border border-gray-200 bg-white p-5 md:p-6">
          <PageTitle
            center
            title="Sign in"
            sub="Use an email code, a passkey or your password."
          />
          <PillTabs
            tabs={[
              { id: "email-otp", label: "Email code" },
              { id: "passkey", label: "Passkey" },
              { id: "password", label: "Password" }
            ]}
            activeTab={activeTab}
            onTabChange={setActiveTab}
          />

          <Show when={status()}>
            <div class="mb-4" aria-live="polite">
              <Show
                when={tone() === "success"}
                fallback={<Error text={status()} />}
              >
                <Success text={status()} />
              </Show>
            </div>
          </Show>

          <Show when={activeTab() === "email-otp"}>
            <SendEmailOTP setStatus={setStatus} />
          </Show>
          <Show when={activeTab() === "password"}>
            <PasswordLogin setStatus={setStatus} />
          </Show>
          <Show when={activeTab() === "passkey"}>
            <PasskeyLogin setStatus={setStatus} />
          </Show>
        </div>
      </Show>
    </>
  );
};

export default Login;
