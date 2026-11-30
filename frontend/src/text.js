// Parsed in an inert document: nothing in the HTML runs or loads here.
export const stripHtml = html => {
  const doc = new DOMParser().parseFromString(html || "", "text/html");
  doc.body
    .querySelectorAll("pre, table, script, style, img")
    .forEach(el => el.remove());
  doc.body
    .querySelectorAll("br, p, div, h1, h2, h3, h4, h5, h6, li, blockquote, tr")
    .forEach(el => el.append(" "));
  return doc.body.textContent.replace(/\s+/g, " ").trim();
};
