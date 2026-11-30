import UiAvatar from "../ui/Avatar";

// The name sits beside the avatar, so the image itself says nothing to a reader.
const Avatar = props => (
  <span aria-hidden="true" class="contents">
    <UiAvatar
      name={props.name}
      src={props.photo}
      px={32}
      tone="bg-field-indigo-50 text-field-indigo-700"
      lazy
      class="h-8 w-8 rounded-full text-xs"
    />
  </span>
);

export default Avatar;
