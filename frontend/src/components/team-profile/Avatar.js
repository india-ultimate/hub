import UiAvatar from "../ui/Avatar";

const Avatar = props => (
  <UiAvatar
    src={props.src}
    name={props.name}
    px="40"
    lazy
    class={`${props.size} rounded-full text-xs`}
  />
);

export default Avatar;
