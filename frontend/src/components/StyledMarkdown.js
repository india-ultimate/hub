import remarkGfm from "remark-gfm";
import slug from "slug";
import { createEffect } from "solid-js";
import { SolidMarkdown } from "solid-markdown";

import { assetURL } from "../utils";

/** Page styling for About, Contact, Legal, Terms, Privacy and Help. */
export const documentClassMap = {
  a: "font-semibold text-field-indigo-500 underline hover:no-underline",
  p: "mb-3 leading-relaxed text-gray-700",
  h1: "mb-4 mt-10 font-display text-3xl font-extrabold text-gray-900 md:text-4xl first:mt-0",
  h2: "mb-3 mt-10 font-display text-2xl font-bold text-gray-900 first:mt-0",
  h3: "mb-2 mt-6 font-display text-lg font-semibold text-gray-900",
  ol: "mb-3 list-outside list-decimal space-y-1 pl-6 text-gray-700",
  ul: "mb-3 list-outside list-disc space-y-1 pl-6 text-gray-700",
  img: "my-4 h-auto max-w-full rounded-lg border border-gray-200",
  table: "w-full text-left text-sm text-gray-700",
  thead: "bg-gray-50 text-xs uppercase tracking-wider text-gray-600",
  th: "px-4 py-3 font-semibold",
  "tbody tr": "border-b border-gray-100",
  "tbody td": "px-4 py-3"
};

// Markdown comes from tournament admins and LLM replies, and solid-markdown
// passes URLs through as written: allow only web, mail and phone links, and
// relative ones (no scheme before the first "/", "?" or "#").
export const safeUrl = url => {
  const colon = url.indexOf(":");
  const path = url.search(/[/?#]/);
  if (colon === -1 || (path !== -1 && path < colon)) return url;
  return /^(https?|mailto|tel)$/i.test(url.slice(0, colon)) ? url : "";
};

const imageUrl = url => {
  const safe = safeUrl(url);
  return safe && !/^[a-z][a-z0-9+.-]*:/i.test(safe) && !safe.startsWith("/")
    ? assetURL(safe)
    : safe;
};

const TailwindMarkdown = props => {
  let divRef;
  const classMap = () => props.classMap || documentClassMap;

  // An effect, not onMount: streamed replies swap these nodes out as tokens
  // arrive, and anything rendered after mount would otherwise go unstyled.
  createEffect(() => {
    props.markdown;
    const map = classMap();
    if (!divRef) return;

    for (const tag in map) {
      divRef.querySelectorAll(tag).forEach(el => {
        el.setAttribute("class", map[tag]);
      });
    }

    if (props.wrapTables) {
      divRef.querySelectorAll("table").forEach(t => {
        if (t.parentElement.dataset.scroll) return;
        const box = document.createElement("div");
        box.className = "mb-5 overflow-x-auto";
        box.dataset.scroll = "true";
        t.replaceWith(box);
        box.append(t);
      });
    }

    if (props.headingIds !== false) {
      divRef.querySelectorAll("h1").forEach(el => {
        el.setAttribute("id", slug(el.innerText));
      });
    }
  });

  return (
    <div ref={divRef}>
      <SolidMarkdown
        remarkPlugins={[remarkGfm]}
        transformLinkUri={safeUrl}
        transformImageUri={imageUrl}
        children={props.markdown}
      />
    </div>
  );
};

export default TailwindMarkdown;
