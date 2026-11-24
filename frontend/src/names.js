const titleCase = word =>
  word.replace(
    /\p{L}+/gu,
    part => part[0].toUpperCase() + part.slice(1).toLowerCase()
  );

export const displayFirstName = raw => {
  const name = (raw ?? "").trim().replace(/\s+/g, " ");
  if (!/\p{L}/u.test(name) || /^\p{L}\.?$/u.test(name)) return null;
  const unmixed = name === name.toLowerCase() || name === name.toUpperCase();
  return unmixed ? name.split(" ").map(titleCase).join(" ") : name;
};
