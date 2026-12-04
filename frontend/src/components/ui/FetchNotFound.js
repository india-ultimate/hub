import { Show } from "solid-js";

import { errorText, signInHref } from "../../utils";
import Button from "./Button";
import NotFound from "./NotFound";

// The server said why it couldn't (`message`), or the load itself failed
// (`error`): then say what went wrong and offer to try again or sign in.
const FetchNotFound = props => (
  <Show
    when={props.error}
    fallback={
      <NotFound
        title={`${props.what ?? "Tournament"} could not be fetched.`}
        body={props.message}
        action={
          <Button href={props.href ?? "/tournaments"}>
            {props.label ?? "Back to Tournaments Page"}
          </Button>
        }
      />
    }
  >
    <NotFound
      title={`Couldn't load this ${(props.what ?? "Tournament").toLowerCase()}`}
      body={errorText(props.error)}
      action={
        <Show
          when={props.error?.status === 401}
          fallback={
            <Button onClick={() => props.onRetry?.()}>Try again</Button>
          }
        >
          <Button href={signInHref()}>Sign in</Button>
        </Show>
      }
    />
  </Show>
);

export default FetchNotFound;
