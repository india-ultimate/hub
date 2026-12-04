import { Show } from "solid-js";

import { errorText } from "../../utils";
import Button from "./Button";
import LoadError from "./LoadError";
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
    <LoadError
      illustrated
      role="alert"
      message={`Couldn't load this ${(props.what ?? "Tournament").toLowerCase()}`}
      body={errorText(props.error)}
      error={props.error}
      onRetry={() => props.onRetry?.()}
    />
  </Show>
);

export default FetchNotFound;
