import { Disc } from "./home/disc";
import Button from "./ui/Button";

const Error404 = () => (
  <div class="mx-auto flex max-w-md flex-col items-center py-10 text-center">
    <div class="w-40 md:w-56">
      <Disc size={60} class="h-auto w-full" />
      <div class="mt-1 h-0.5 w-full rounded-full bg-gray-200" />
    </div>
    <p class="mt-4 text-sm font-bold uppercase tracking-wider text-field-saffron-700">
      404
    </p>
    <h1 class="mt-1 font-display text-3xl font-extrabold text-gray-900 md:text-4xl">
      Page Not Found
    </h1>
    <p class="mt-2 text-gray-600">
      We couldn't find that page. The link may be old or mistyped.
    </p>
    <Button href="/" title="Return Home" class="mt-6">
      Return Home
    </Button>
  </div>
);

export default Error404;
