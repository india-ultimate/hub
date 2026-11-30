import README from "../../../README.md";
import StyledMarkdown from "./StyledMarkdown";
import PageTitle from "./ui/PageTitle";

const About = () => {
  const start = "<!-- about:start -->";
  const end = "<!-- about:end -->";
  const markdown = README.split(start)[1].split(end)[0];
  return (
    <div class="mx-auto max-w-3xl">
      <PageTitle title="About" />
      <StyledMarkdown markdown={markdown} wrapTables />
    </div>
  );
};

export default About;
