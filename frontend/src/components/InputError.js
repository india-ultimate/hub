/**
 * Input error that tells the user what to do to fix the problem.
 */
const InputError = props => {
  return (
    <div class="pt-2 text-sm text-red-700" id={`${props.name}-error`}>
      {props.error}
    </div>
  );
};
export default InputError;
