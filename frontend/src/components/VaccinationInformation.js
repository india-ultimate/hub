import { vaccinationChoices } from "../constants";
import { getLabel } from "../utils";
import DefList from "./ui/DefList";

const VaccinationInformation = props => {
  const vaccinated = () => props?.vaccination?.is_vaccinated;
  return (
    <DefList
      rows={[
        { label: "Vaccinated?", value: vaccinated() ? "Yes" : "No" },
        {
          label: "Vaccination name",
          value: getLabel(vaccinationChoices, props?.vaccination?.name),
          show: !!vaccinated()
        },
        {
          label: "Vaccination certificate",
          value: (
            <a
              href={props?.vaccination?.certificate}
              target="_blank"
              class="font-semibold text-field-indigo-500 underline"
            >
              View Certificate
            </a>
          ),
          show: !!vaccinated()
        },
        {
          label: "Reason",
          value: props?.vaccination?.explain_not_vaccinated,
          show: !vaccinated()
        }
      ]}
    />
  );
};

export default VaccinationInformation;
