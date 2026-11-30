import contact from "../markdowns/contact.md";
import StyledMarkdown from "./StyledMarkdown";
import PageTitle from "./ui/PageTitle";

const ContactUs = () => {
  return (
    <div class="mx-auto max-w-3xl">
      <PageTitle title="Contact us" />
      <StyledMarkdown markdown={contact} wrapTables />
    </div>
  );
};

export default ContactUs;
