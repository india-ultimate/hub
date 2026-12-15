import guide from "../../markdowns/razorpay-setup.md";
import StyledMarkdown from "../StyledMarkdown";
import PageTitle from "../ui/PageTitle";

const RazorpayGuide = () => (
  <div class="mx-auto max-w-3xl">
    <PageTitle title="Connect your Razorpay account" />
    <StyledMarkdown markdown={guide} wrapTables />
  </div>
);

export default RazorpayGuide;
