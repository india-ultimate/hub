import { Show } from "solid-js";

import { chip } from "../ui";
import { displayDate, isCollegeIdActive } from "../utils";
import DefList from "./ui/DefList";

const link = "font-semibold text-field-indigo-500 underline";

const CollegeIDInformation = props => (
  <DefList
    rows={[
      { label: "Name", value: `${props?.college_id?.ocr_name || "0"}% match` },
      {
        label: "College",
        value: `${props?.college_id?.ocr_college || "0"}% match`
      },
      { label: "Expiry date", value: displayDate(props?.college_id?.expiry) },
      {
        label: "ID card",
        value: (
          <Show
            when={!props?.college_id?.images_removed_at}
            fallback={`Expired ${displayDate(
              props?.college_id?.expiry
            )} · images removed`}
          >
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
              <Show when={!isCollegeIdActive(props?.college_id)}>
                <span class={`${chip} bg-red-50 text-red-700`}>Expired</span>
              </Show>
              <a
                href={props?.college_id?.card_front}
                target="_blank"
                class={link}
              >
                View Front
              </a>
              <a
                href={props?.college_id?.card_back}
                target="_blank"
                class={link}
              >
                View Back
              </a>
            </div>
          </Show>
        )
      }
    ]}
  />
);

export default CollegeIDInformation;
