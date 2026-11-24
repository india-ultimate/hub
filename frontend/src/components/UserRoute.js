import { Navigate, Route, useLocation } from "@solidjs/router";
import { children, createResource, Match, Suspense, Switch } from "solid-js";

import { PageSkeleton } from "../skeletons/primitives";
import { useStore } from "../store";
import { canManageTournaments, fetchUserData } from "../utils";

const WithUserData = props => {
  const [store, { userFetchSuccess, userFetchFailure }] = useStore();
  const location = useLocation();
  const c = children(() => props.children);
  const [userData] = createResource(!store.userFetched, () =>
    fetchUserData(userFetchSuccess, userFetchFailure)
  );

  const canView = () => {
    if (props.staffOrDirector) {
      return store.userFetched && canManageTournaments(store?.data);
    }
    if (props.poster) {
      return store.userFetched && store?.data?.can_post_announcements;
    }
    if (props.creator) {
      return store.userFetched && store?.data?.can_create_forms;
    }
    if (props.nationalTeams) {
      return store.userFetched && store?.data?.can_manage_national_teams;
    }
    if (!props.admin) {
      return true;
    }
    return store.userFetched && store?.data?.is_staff;
  };

  return (
    <Suspense fallback={<PageSkeleton />}>
      {/* NOTE: userData() doesn't have any real data, but we "read" it to be able to use the Suspense functionality */}
      <Switch>
        <Match
          when={
            userData() ||
            (store.userFetched && store?.data?.username && canView())
          }
        >
          <>{c()}</>
        </Match>
        <Match
          when={
            userData() ||
            (store.userFetched && store?.data?.username && !canView())
          }
        >
          <p class="my-12 text-lg text-gray-500 md:text-xl lg:text-2xl">
            Sorry, you do not have access to this page
          </p>
        </Match>
        <Match
          when={userData() || (store.userFetched && !store?.data?.username)}
        >
          {/* Back here after signing in, as a link from an email or a chat expects. */}
          <Navigate
            href={`/login?redirect=${encodeURIComponent(
              location.pathname + location.search
            )}`}
          />
        </Match>
      </Switch>
    </Suspense>
  );
};

const UserRoute = props => {
  if (props.element) {
    return (
      <Route
        {...props}
        component={null}
        element={
          <WithUserData
            admin={props.admin}
            staffOrDirector={props.staffOrDirector}
            poster={props.poster}
            creator={props.creator}
            nationalTeams={props.nationalTeams}
          >
            {props.element}
          </WithUserData>
        }
      />
    );
  } else if (props.component) {
    return (
      <Route
        {...props}
        component={null}
        element={
          <WithUserData
            admin={props.admin}
            staffOrDirector={props.staffOrDirector}
            poster={props.poster}
            creator={props.creator}
            nationalTeams={props.nationalTeams}
          >
            <props.component />
          </WithUserData>
        }
      />
    );
  }
};

export default UserRoute;
