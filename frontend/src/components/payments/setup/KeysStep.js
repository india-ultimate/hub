import { createSignal } from "solid-js";

import { fieldClass, fieldLabel } from "../../../ui";
import { errorText } from "../../../utils";
import Button from "../../ui/Button";
import FieldError from "./FieldError";

// A save that fails says which field is wrong; anything else is general.
const KeysStep = props => {
  const [keyId, setKeyId] = createSignal("");
  const [secret, setSecret] = createSignal("");
  const [shown, setShown] = createSignal(false);
  const [busy, setBusy] = createSignal(false);
  const [errors, setErrors] = createSignal({});

  const submit = async e => {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    try {
      await props.onSave({ key_id: keyId(), key_secret: secret() });
    } catch (error) {
      const field = error.status === 400 ? error.body?.field : null;
      setErrors({ [field || "general"]: errorText(error) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} class="space-y-4" novalidate>
      <div>
        <label for="setup-key-id" class={fieldLabel}>
          Key ID
        </label>
        <input
          id="setup-key-id"
          value={keyId()}
          onInput={e => setKeyId(e.currentTarget.value)}
          autocomplete="off"
          spellcheck={false}
          placeholder="rzp_live_..."
          aria-invalid={errors().key_id ? "true" : undefined}
          aria-describedby={errors().key_id ? "setup-key-id-error" : undefined}
          class={`${fieldClass} font-mono`}
        />
        <FieldError id="setup-key-id-error" message={errors().key_id} />
      </div>
      <div>
        <label for="setup-key-secret" class={fieldLabel}>
          Key Secret
        </label>
        <div class="flex gap-2">
          <input
            id="setup-key-secret"
            type={shown() ? "text" : "password"}
            value={secret()}
            onInput={e => setSecret(e.currentTarget.value)}
            autocomplete="off"
            spellcheck={false}
            aria-invalid={errors().key_secret ? "true" : undefined}
            aria-describedby={
              errors().key_secret ? "setup-key-secret-error" : undefined
            }
            class={`${fieldClass} min-w-0 flex-1 font-mono`}
          />
          <Button
            variant="ghost"
            aria-pressed={shown() ? "true" : "false"}
            onClick={() => setShown(!shown())}
          >
            {shown() ? "Hide" : "Show"}
          </Button>
        </div>
        <FieldError id="setup-key-secret-error" message={errors().key_secret} />
      </div>
      <FieldError message={errors().general} />
      <Button type="submit" disabled={busy()}>
        {busy() ? "Checking with Razorpay…" : "Save keys"}
      </Button>
    </form>
  );
};

export default KeysStep;
