// Emphasis in the tour's text: **bold**, _italic_ and [role:words], where the
// role names the chart mark the words are coloured like. Returns plain-text
// segments, each with its emphasis; throws on a marker left open or unknown.
export const ROLES = ["rating", "diff", "opp", "miss", "you"];

export const richText = source => {
  const out = [];
  let [text, bold, italic, role] = ["", false, false, null];
  const flush = () => {
    if (text) out.push({ text, bold, italic, role });
    text = "";
  };
  for (let i = 0; i < source.length; i++) {
    const opener = /^\[(\w+):/.exec(source.slice(i, i + 12));
    if (source.startsWith("**", i)) {
      flush();
      bold = !bold;
      i++;
    } else if (source[i] === "_") {
      flush();
      italic = !italic;
    } else if (source[i] === "[") {
      if (!opener || !ROLES.includes(opener[1]) || role)
        throw new Error(`Bad [role: at ${i} in: ${source}`);
      flush();
      role = opener[1];
      i += opener[0].length - 1;
    } else if (source[i] === "]") {
      if (!role) throw new Error(`Stray ] at ${i} in: ${source}`);
      flush();
      role = null;
    } else text += source[i];
  }
  flush();
  if (bold || italic || role) throw new Error(`Unclosed marker in: ${source}`);
  return out;
};
