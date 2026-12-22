// The caller clears the container on selection changes and discards stale responses.
export function renderLineage(container, graph) {
  const section = document.createElement('section');
  const add = (tag, value) => { const el = document.createElement(tag); el.textContent = value; section.append(el); };
  add('h4', 'Links for ' + graph.activity_id);
  add('p', graph.study + ' · ' + graph.version + ' · ' + graph.scope + ' · ' + graph.state + ' (local rehearsal only)');
  for (const e of graph.edges) add('p', e.source.slice(2).join(' / ') + ' → ' + e.target.slice(2).join(' / ') + ': ' + JSON.stringify(e.evidence));
  for (const gap of graph.gaps) add('p', 'Unresolved: ' + gap);
  if (graph.truncated) add('p', 'Partial graph: display limit reached.');
  container.replaceChildren(section);
}
