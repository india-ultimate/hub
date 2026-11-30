import privacy from "../markdowns/privacy.md";
import StyledMarkdown from "./StyledMarkdown";
import PageTitle from "./ui/PageTitle";

const PrivacyPolicy = () => {
  return (
    <div class="mx-auto max-w-3xl">
      <PageTitle title="Privacy policy" />
      <StyledMarkdown markdown={privacy} wrapTables />
    </div>
  );
};

export default PrivacyPolicy;
