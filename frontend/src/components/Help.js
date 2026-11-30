import help from "../help.md";
import StyledMarkdown from "./StyledMarkdown";
import Button from "./ui/Button";
import Card from "./ui/Card";
import PageTitle from "./ui/PageTitle";

const Help = () => (
  <div class="mx-auto max-w-3xl">
    <PageTitle title="Help" sub="Answers, and how to reach us." />
    <StyledMarkdown markdown={help} wrapTables />
    <Card class="mt-8 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h2 class="font-display text-lg font-bold text-gray-900">
          Can't find it? Raise a ticket
        </h2>
        <p class="mt-1 text-sm text-gray-600">
          Tell us what you need and the right people at India Ultimate will pick
          it up.
        </p>
      </div>
      <Button href="/tickets/new">New ticket</Button>
    </Card>
  </div>
);

export default Help;
