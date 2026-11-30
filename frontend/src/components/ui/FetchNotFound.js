import Button from "./Button";
import NotFound from "./NotFound";

const FetchNotFound = props => (
  <NotFound
    title={`${props.what ?? "Tournament"} could not be fetched.`}
    body={props.message}
    action={
      <Button href={props.href ?? "/tournaments"}>
        {props.label ?? "Back to Tournaments Page"}
      </Button>
    }
  />
);

export default FetchNotFound;
