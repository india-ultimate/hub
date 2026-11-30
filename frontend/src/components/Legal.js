import legal from "../legal.md";
import StyledMarkdown from "./StyledMarkdown";
import PageTitle from "./ui/PageTitle";

const Legal = () => {
  return (
    <div class="mx-auto max-w-3xl">
      <PageTitle title="Legal" />
      <StyledMarkdown markdown={legal} wrapTables />
    </div>
  );
};

export default Legal;
