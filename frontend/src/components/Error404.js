import Button from "./ui/Button";
import NotFound from "./ui/NotFound";

const Error404 = () => (
  <NotFound
    eyebrow="404"
    title="Page Not Found"
    body="We couldn't find that page. The link may be old or mistyped."
    action={
      <Button href="/" title="Return Home">
        Return Home
      </Button>
    }
  />
);

export default Error404;
