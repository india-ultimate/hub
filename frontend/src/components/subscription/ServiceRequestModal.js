import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { xMark } from "solid-heroicons/solid";
import { createEffect, createSignal, For, onCleanup, Show } from "solid-js";

import { dayYear } from "../../homeTones";
import {
  createServiceRequest,
  fetchServiceRequests,
  searchPlayers
} from "../../queries";
import { chip, chipTone, fieldClass, fieldLabel } from "../../ui";
import ErrorAlert from "../alerts/Error";
import Info from "../alerts/Info";
import Button from "../ui/Button";
import DiscSpinner from "../ui/DiscSpinner";

const ServiceRequestModal = props => {
  const [isOpen, setIsOpen] = createSignal(false);
  const [message, setMessage] = createSignal("");
  const [selectedPlayers, setSelectedPlayers] = createSignal([]);
  const [search, setSearch] = createSignal("");
  const [searchResults, setSearchResults] = createSignal([]);
  const [isSubmitting, setIsSubmitting] = createSignal(false);
  const [status, setStatus] = createSignal("");

  // Fetch existing service requests
  const serviceRequestsQuery = createQuery(
    () => ["service-requests"],
    () => fetchServiceRequests()
  );

  // Search players when search term changes
  createEffect(() => {
    if (search().trim().length > 2) {
      searchPlayers(search(), { pageIndex: 0, pageSize: 10 })
        .then(results => {
          setSearchResults(results?.items || []);
        })
        .catch(() => {
          setSearchResults([]);
        });
    } else {
      setSearchResults([]);
    }
  });

  const openModal = () => {
    setIsOpen(true);
    setMessage("");
    setSelectedPlayers([]);
    setSearch("");
    setStatus("");
  };

  const closeModal = () => {
    setIsOpen(false);
    setMessage("");
    setSelectedPlayers([]);
    setSearch("");
    setStatus("");
  };

  createEffect(() => {
    if (!isOpen()) return;
    const onKey = e => e.key === "Escape" && closeModal();
    document.addEventListener("keydown", onKey);
    onCleanup(() => document.removeEventListener("keydown", onKey));
  });

  const addPlayer = player => {
    if (!selectedPlayers().find(p => p.id === player.id)) {
      setSelectedPlayers([...selectedPlayers(), player]);
    }
    setSearch("");
  };

  const removePlayer = playerId => {
    setSelectedPlayers(selectedPlayers().filter(p => p.id !== playerId));
  };

  const submitServiceRequest = async () => {
    if (!message().trim()) {
      setStatus("Please enter a message");
      return;
    }

    if (selectedPlayers().length === 0) {
      setStatus("Please add at least one player to the request");
      return;
    }

    // A sponsorship is granted for one season, and the API refuses a
    // request that does not name one.
    if (!props.season?.id) {
      setStatus("Please select a season before making a request");
      return;
    }

    setIsSubmitting(true);
    setStatus("");

    try {
      await createServiceRequest({
        type: "REQUEST_SPONSORED_SUBSCRIPTION",
        message: message().trim(),
        service_player_ids: selectedPlayers().map(p => p.id),
        season_id: props.season.id
      });

      setStatus("Service request submitted successfully!");

      // Clear the form
      setMessage("");
      setSelectedPlayers([]);

      // Refresh the service requests list
      serviceRequestsQuery.refetch();
    } catch (error) {
      setStatus(`Error: ${error.message}`);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <>
      {/* Trigger Button */}
      <Button
        variant={props.buttonText ? "secondary" : "ghost"}
        size="sm"
        onClick={openModal}
      >
        {props.buttonText ?? "Request Supported Subscription"}
      </Button>

      {/* Modal */}
      <Show when={isOpen()}>
        <div class="fixed inset-0 z-50 flex items-center justify-center bg-gray-900/50 p-3">
          <div
            role="dialog"
            aria-labelledby="service-request-title"
            class="relative max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-2xl bg-white p-5 shadow-xl md:p-6"
          >
            {/* Header */}
            <div class="mb-4 flex items-center justify-between border-b border-gray-200 pb-4">
              <h3
                id="service-request-title"
                class="font-display text-xl font-extrabold text-gray-900"
              >
                Supported Subscription Requests
              </h3>
              <button
                aria-label="Close"
                onClick={closeModal}
                class="flex h-11 w-11 items-center justify-center rounded-full text-gray-500 transition duration-150 ease-out hover:bg-gray-100 hover:text-gray-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
              >
                <Icon path={xMark} style={{ width: "24px" }} />
              </button>
            </div>

            {/* Existing Requests Section */}
            <div class="mb-8">
              <h4 class="mb-4 font-display text-lg font-bold text-gray-900">
                Your Existing Requests
              </h4>
              <Show
                when={serviceRequestsQuery.isLoading}
                fallback={
                  <Show
                    when={serviceRequestsQuery.data?.length > 0}
                    fallback={
                      <Show
                        when={serviceRequestsQuery.isError}
                        fallback={
                          <Info text="No service requests found. Create your first request below." />
                        }
                      >
                        <ErrorAlert
                          error={serviceRequestsQuery.error}
                          onRetry={() => serviceRequestsQuery.refetch()}
                        />
                      </Show>
                    }
                  >
                    <div class="space-y-4">
                      <For each={serviceRequestsQuery.data}>
                        {request => (
                          <div class="rounded-xl border border-gray-200 p-4">
                            <div class="flex items-center justify-between">
                              <div>
                                <h5 class="font-semibold text-gray-900">
                                  {request.type.replace(/_/g, " ")}
                                </h5>
                                <p class="text-sm text-gray-700">
                                  {request.message}
                                </p>
                                <p class="text-xs text-gray-600">
                                  Created: {dayYear(request.created_at)}
                                </p>
                                <Show
                                  when={request.service_players?.length > 0}
                                >
                                  <p class="text-xs text-gray-600">
                                    Players:{" "}
                                    {request.service_players
                                      .map(p => p.full_name)
                                      .join(", ")}
                                  </p>
                                </Show>
                              </div>
                              <span
                                class={`${chip} ${
                                  request.status === "APPROVED"
                                    ? "bg-field-green-50 text-field-green-700"
                                    : request.status === "REJECTED"
                                      ? "bg-red-50 text-red-700"
                                      : chipTone.live
                                }`}
                              >
                                {request.status}
                              </span>
                            </div>
                          </div>
                        )}
                      </For>
                    </div>
                  </Show>
                }
              >
                <DiscSpinner standalone size={24} />
              </Show>
            </div>

            {/* Divider */}
            <div class="mb-8 border-t border-gray-200" />

            {/* Create New Request Section */}
            <div class="space-y-4">
              <h4 class="font-display text-lg font-bold text-gray-900">
                Create New Supported Subscription Request
              </h4>
              <Show when={props.season?.name}>
                <p class="text-sm text-gray-600">
                  For {props.season.name}. A grant covers one season.
                </p>
              </Show>

              {/* Message Input */}
              <div>
                <label class={fieldLabel}>
                  Request Message <span class="text-red-700">*</span>
                </label>
                <textarea
                  class={fieldClass}
                  rows="4"
                  placeholder="Please elaborate on why you/other players added need supported subscription?"
                  value={message()}
                  onInput={e => setMessage(e.target.value)}
                />
              </div>

              {/* Player Search */}
              <div>
                <label class={fieldLabel}>
                  Add Players <span class="text-red-700">*</span>
                  <span class="ml-2 text-sm font-normal text-gray-600">
                    (At least 1 player required)
                  </span>
                </label>

                {/* Add Current User Button */}
                <Show
                  when={
                    props.currentPlayer &&
                    !selectedPlayers().find(
                      p => p.id === props.currentPlayer.id
                    )
                  }
                >
                  <Button
                    variant="ghost"
                    size="sm"
                    class="mb-2"
                    onClick={() => addPlayer(props.currentPlayer)}
                  >
                    + Add Myself ({props.currentPlayer.full_name})
                  </Button>
                </Show>

                <div class="relative">
                  <input
                    type="text"
                    class={fieldClass}
                    placeholder="Search players by name..."
                    value={search()}
                    onInput={e => setSearch(e.target.value)}
                  />
                </div>

                {/* Search Results */}
                <Show when={searchResults().length > 0}>
                  <div class="mt-2 max-h-40 divide-y divide-gray-100 overflow-y-auto rounded-xl border border-gray-200 bg-white">
                    <For each={searchResults()}>
                      {player => (
                        <button
                          class="min-h-11 w-full px-4 py-2 text-left text-sm hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-field-indigo-500"
                          onClick={() => addPlayer(player)}
                        >
                          <div class="font-medium">{player.full_name}</div>
                          <div class="text-xs text-gray-600">
                            {player.email}
                          </div>
                        </button>
                      )}
                    </For>
                  </div>
                </Show>
              </div>

              {/* Selected Players */}
              <Show when={selectedPlayers().length > 0}>
                <div>
                  <label class={fieldLabel}>Selected Players</label>
                  <div class="space-y-2">
                    <For each={selectedPlayers()}>
                      {player => (
                        <div class="flex items-center justify-between rounded-xl bg-field-indigo-50 py-1 pl-3 pr-1">
                          <span class="text-sm font-semibold text-field-indigo-700">
                            {player.full_name}
                          </span>
                          <button
                            aria-label={`Remove ${player.full_name}`}
                            onClick={() => removePlayer(player.id)}
                            class="flex h-11 w-11 items-center justify-center rounded-full text-field-indigo-700 hover:bg-field-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
                          >
                            <Icon path={xMark} style={{ width: "16px" }} />
                          </button>
                        </div>
                      )}
                    </For>
                  </div>
                </div>
              </Show>

              {/* Status Message */}
              <Show when={status()}>
                <div
                  class={`rounded-xl p-3 text-sm font-semibold ${
                    status().includes("Error")
                      ? "bg-red-50 text-red-700"
                      : status().includes("successfully")
                        ? "bg-field-green-50 text-field-green-700"
                        : "bg-field-indigo-50 text-field-indigo-700"
                  }`}
                >
                  {status()}
                </div>
              </Show>

              {/* Action Buttons */}
              <div class="flex justify-end gap-3 pt-4">
                <Button variant="ghost" size="sm" onClick={closeModal}>
                  Cancel
                </Button>
                <Button
                  size="sm"
                  onClick={submitServiceRequest}
                  disabled={
                    isSubmitting() ||
                    !message().trim() ||
                    selectedPlayers().length === 0 ||
                    !props.season?.id
                  }
                >
                  <Show when={isSubmitting()} fallback="Submit Request">
                    <div class="flex items-center gap-2">
                      <DiscSpinner />
                      <span>Submitting...</span>
                    </div>
                  </Show>
                </Button>
              </div>
            </div>
          </div>
        </div>
      </Show>
    </>
  );
};

export default ServiceRequestModal;
