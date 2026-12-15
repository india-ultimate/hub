export const guideSection = (markdown, heading) => {
  const lines = markdown.split("\n");
  const start = lines.findIndex(l => l.trim() === `## ${heading}`);
  if (start === -1) return "";
  const rest = lines.slice(start + 1);
  const end = rest.findIndex(l => l.startsWith("## "));
  return (end === -1 ? rest : rest.slice(0, end)).join("\n").trim();
};
