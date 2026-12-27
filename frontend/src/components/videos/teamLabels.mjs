const key = text => (text ?? "").trim().toLowerCase();

/**
 * Each team's label for the Watch page's team box: its name, or, when another
 * team shares the name, the name and city, or the slug when the city is
 * missing or shared too. Names and cities are compared ignoring case, since
 * the box matches what people type ignoring case.
 */
export const teamLabels = list =>
  list.map(t => {
    const namesakes = list.filter(u => key(u.name) === key(t.name));
    if (namesakes.length === 1) return { ...t, label: t.name };
    const cityShared =
      !t.city || namesakes.filter(u => key(u.city) === key(t.city)).length > 1;
    return { ...t, label: `${t.name} (${cityShared ? t.slug : t.city})` };
  });
