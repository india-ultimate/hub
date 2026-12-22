// The post's typography: the page that reads it and the editor that writes it.
export const postProse =
  "prose prose-sm max-w-none dark:prose-invert md:prose-base lg:prose-lg prose-headings:font-display prose-headings:text-gray-900 prose-code:before:content-none prose-code:after:content-none prose-code:rounded prose-code:bg-gray-100 prose-code:px-1 prose-code:py-0.5 prose-code:font-medium prose-code:text-gray-900 dark:prose-code:bg-gray-800 dark:prose-code:text-gray-100 prose-pre:whitespace-pre-wrap prose-pre:rounded-lg prose-pre:border prose-pre:border-gray-200 prose-pre:bg-gray-50 prose-pre:pr-12 prose-pre:text-gray-800 dark:prose-pre:border-gray-700 dark:prose-pre:bg-gray-800 dark:prose-pre:text-gray-100 [&_pre_code]:!bg-transparent [&_pre_code]:!p-0 [&_pre_code]:!font-normal prose-a:text-field-indigo-500 prose-li:my-1 prose-li:marker:text-gray-500 [&_h1:first-child]:mt-6 [&_h2:first-child]:mt-6 hover:prose-a:text-field-indigo-700 [&_img]:!h-auto [&_img]:object-contain [&_video]:w-full [&_video]:rounded-lg [&_li]:!list-item [&_ol]:!list-decimal [&_ol]:!pl-6 [&_table]:!my-2 [&_table]:!mb-4 [&_table]:border [&_table]:border-gray-200 dark:[&_table]:border-gray-700 [&_td]:border [&_td]:border-gray-200 [&_td]:!px-2 [&_td]:!py-1 [&_td]:!text-xs dark:[&_td]:border-gray-700 sm:[&_td]:!px-4 sm:[&_td]:!py-2 sm:[&_td]:!text-sm [&_th]:border [&_th]:border-gray-200 [&_th]:!px-2 [&_th]:!py-1 [&_th]:!text-xs dark:[&_th]:border-gray-700 sm:[&_th]:!px-4 sm:[&_th]:!py-2 sm:[&_th]:!text-sm [&_ul]:!list-disc [&_ul]:!pl-6";

// What the editor drops from a post written in the admin's old editor.
const UNSUPPORTED = /<iframe|<style|<font|style=/i;
export const hasUnsupportedFormatting = html => UNSUPPORTED.test(html);

// The server's validation messages name the field they are about.
const FIELD_PATTERNS = [
  ["title", /title/i],
  ["content", /content|empty/i],
  ["action_url", /url|link/i],
  ["action_text", /action|button|label/i]
];
export const errorField = message =>
  FIELD_PATTERNS.find(([, pattern]) => pattern.test(message))?.[0] ?? "form";

export const ASSIST_UNAVAILABLE = {
  minor: "AI help isn't available for under-18 accounts.",
  limit: "You've used today's AI checks. They reset tomorrow.",
  too_long:
    "This announcement is too long for AI help. Shorten it to under 8,000 characters.",
  busy: "AI help is busy right now. Try again in a while.",
  blocked:
    "This announcement has personal details the AI can't take. Remove them and try again.",
  off: "AI help isn't available right now.",
  failed: "AI help isn't available right now."
};
