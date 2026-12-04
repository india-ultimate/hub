// Turns any failed response into an Error whose message a person can act on:
// the server's own reason when it gave one, else a plain sentence for the
// status. No imports, so Node can test it on its own.

const BY_STATUS = {
  401: "You're signed out. Sign in again to continue.",
  403: "You don't have access to this.",
  404: "Hub couldn't find that. It may have been removed.",
  429: "Too many tries. Wait a minute and try again.",
  502: "Hub is briefly unavailable. Try again in a minute.",
  503: "Hub is briefly unavailable. Try again in a minute.",
  504: "Hub is briefly unavailable. Try again in a minute."
};

const problem = item => {
  const field = item?.loc?.at?.(-1);
  return field != null ? `${field}: ${item.msg}` : String(item?.msg ?? item);
};

export const messageFor = (status, body) => {
  if (typeof body?.message === "string" && body.message) return body.message;
  if (Array.isArray(body?.detail) && body.detail.length)
    return body.detail.map(problem).join("\n");
  // Ninja's own "Unauthorized" and "Not Found" say less than ours do.
  if (
    typeof body?.detail === "string" &&
    body.detail &&
    ![401, 404].includes(status)
  )
    return body.detail;
  if (BY_STATUS[status]) return BY_STATUS[status];
  // The screen offers Try again next to this, so the sentence doesn't.
  return status >= 500
    ? `Something went wrong on Hub's side (error ${status}).`
    : `Hub couldn't do that (error ${status}).`;
};

export const apiError = async response => {
  let body = null;
  try {
    const text = await response.text();
    try {
      body = JSON.parse(text);
    } catch {
      body = text || null;
    }
  } catch {
    body = null;
  }
  const error = new Error(messageFor(response.status, body));
  error.status = response.status;
  error.body = body;
  // Hub also answers 401 to signed-in people it won't let do something;
  // those carry their own message.
  error.signedOut =
    response.status === 401 &&
    !(typeof body?.message === "string" && body.message);
  return error;
};
