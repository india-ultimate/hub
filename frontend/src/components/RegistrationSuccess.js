import Player from "./Player";
import Card from "./ui/Card";
import PageTitle from "./ui/PageTitle";
import SuccessMoment from "./ui/SuccessMoment";

const RegistrationSuccess = props => (
  <div>
    <PageTitle eyebrow="Registration" title="Successful Registration" />
    <SuccessMoment celebrate text="Your details are saved." />
    <Card class="mt-4">
      <Player player={props.player} others={props.others} ward={props.ward} />
    </Card>
  </div>
);

export default RegistrationSuccess;
