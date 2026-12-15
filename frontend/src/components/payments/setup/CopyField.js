import { createSignal, onCleanup } from "solid-js";

import { fieldClass, fieldLabel } from "../../../ui";
import Button from "../../ui/Button";

// Falls back to selecting the text when the browser won't write to the
// clipboard (plain http, or permission refused), so Ctrl+C still works.
const CopyField = props => {
  let input;
  const [copied, setCopied] = createSignal(false);
  let timer;
  onCleanup(() => clearTimeout(timer));
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(props.value);
      setCopied(true);
      clearTimeout(timer);
      timer = setTimeout(() => setCopied(false), 2500);
    } catch {
      input.focus();
      input.select();
    }
  };
  return (
    <div>
      <label for={props.id} class={fieldLabel}>
        {props.label}
      </label>
      <div class="flex gap-2">
        <input
          ref={input}
          id={props.id}
          readonly
          value={props.value}
          onFocus={e => e.currentTarget.select()}
          class={`${fieldClass} min-w-0 flex-1 font-mono text-sm`}
        />
        <Button variant="ghost" onClick={copy}>
          Copy
        </Button>
      </div>
      <p
        class="mt-1 min-h-[1.25rem] text-sm font-semibold text-field-green-700"
        aria-live="polite"
      >
        {copied() ? "✓ Copied" : ""}
      </p>
    </div>
  );
};

export default CopyField;
