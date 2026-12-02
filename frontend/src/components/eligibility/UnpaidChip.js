import { chip, chipTone } from "../../ui";

const UnpaidChip = () => (
  <span class={`${chip} ${chipTone.done}`}>Not paid yet</span>
);

export default UnpaidChip;
