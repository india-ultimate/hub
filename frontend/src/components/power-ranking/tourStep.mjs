import { useLocation, useNavigate } from "@solidjs/router";

import { stepFromParam, TOUR_STEPS } from "./tour.mjs";

// The tour's step, kept in ?step= so a step can be shared. Moving between steps
// replaces the history entry, keeps the scroll position and drops any #anchor:
// the router scrolls to an anchor on every navigation, even with scroll off.
export const useTourStep = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const count = TOUR_STEPS.length;
  const step = () => stepFromParam(location.query.step, count);
  const go = n => {
    const query = new URLSearchParams(location.search);
    if (n <= 1) query.delete("step");
    else query.set("step", Math.min(n, count));
    const search = query.toString();
    navigate(`${location.pathname}${search ? `?${search}` : ""}`, {
      replace: true,
      scroll: false
    });
  };
  return [step, go];
};
