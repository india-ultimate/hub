import { accreditationChoices } from "../../constants";
import { displayDate, getLabel } from "../../utils";
import DefList from "../ui/DefList";

const link = "font-semibold text-field-indigo-500 underline";

const AccreditationInformation = props => (
  <DefList
    rows={[
      {
        label: "Accreditation level",
        value: getLabel(accreditationChoices, props?.accreditation?.level)
      },
      {
        label: "Accreditation valid?",
        value: props?.accreditation?.is_valid ? "Yes" : "No"
      },
      {
        label: "Accreditation date",
        value: displayDate(props?.accreditation?.date)
      },
      {
        label: "Expiry date",
        value: displayDate(props?.accreditation?.expiry_date)
      },
      {
        label: "Certificate code",
        value: props?.accreditation?.certificate_code,
        show: !!props?.accreditation?.certificate_code
      },
      {
        label: "Accreditation certificate",
        value: (
          <a
            href={props?.accreditation?.certificate}
            target="_blank"
            class={link}
          >
            View Certificate
          </a>
        )
      }
    ]}
  />
);

export default AccreditationInformation;
