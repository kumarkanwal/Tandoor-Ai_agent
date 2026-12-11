/** Render a deliberately small Markdown subset using DOM nodes only. */
export function renderText(text: string): DocumentFragment {
  const fragment = document.createDocumentFragment();
  let list: HTMLOListElement | HTMLUListElement | null = null;
  for (const [index, line] of text.split("\n").entries()) {
    const match = line.match(/^(?:(-) |(\d+)\. )(.*)$/);
    if (match) {
      const kind = match[1] ? "ul" : "ol";
      if (!list || list.tagName.toLowerCase() !== kind) {
        list = document.createElement(kind);
        fragment.append(list);
      }
      const item = document.createElement("li");
      appendBold(item, match[3]);
      list.append(item);
    } else {
      if (index > 0 && !list) fragment.append(document.createElement("br"));
      list = null;
      appendBold(fragment, line);
    }
  }
  return fragment;
}

function appendBold(parent: Node, text: string): void {
  const pieces = text.split(/(\*\*[^*]+\*\*)/g);
  for (const part of pieces) {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      const strong = document.createElement("strong");
      strong.textContent = part.slice(2, -2);
      parent.appendChild(strong);
    } else parent.appendChild(document.createTextNode(part));
  }
}

export function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
