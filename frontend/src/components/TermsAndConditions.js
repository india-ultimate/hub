import terms from "../markdowns/terms.md";
import StyledMarkdown from "./StyledMarkdown";
import PageTitle from "./ui/PageTitle";

const TermsAndConditions = () => {
  return (
    <div class="mx-auto max-w-3xl">
      <PageTitle title="Terms and conditions" />
      <StyledMarkdown markdown={terms} wrapTables />
    </div>
  );
};

export default TermsAndConditions;
