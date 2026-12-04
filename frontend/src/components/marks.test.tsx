import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Markdown, placedMarks } from "./Markdown";

// 0.9.18: each underline is rendered by the caller with its own index, so pointing at it shows its finding.
describe("answer-check marks", () => {
  const source = "Approva sia il CISO Marco Bellandi che il CIO Roberto Fabbri [2].\n\nUn P1 si notifica entro 30 minuti [1].";
  const marks = [{ text: "Roberto Fabbri" }, { text: "Marco Bellandi" }, { text: "30", within: "Un P1 si notifica entro 30 minuti" }];

  it("gives each mark its own index", () => {
    const seen: number[] = [];
    const html = renderToStaticMarkup(<Markdown source={source} marks={marks}
      mark={(k, children, key) => { seen.push(k); return <mark key={key} data-k={k}>{children}</mark>; }} />);
    expect(seen.sort()).toEqual([0, 1, 2]);
    expect(html).toContain('<mark data-k="0">Roberto Fabbri</mark>');
    expect(html).toContain('<mark data-k="1">Marco Bellandi</mark>');
    expect(html).toContain('<mark data-k="2">30</mark>');
    expect(html).not.toMatch(/[-]/);
  });

  it("never marks a number inside another mark's marker", () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ text: `Nome${i} Cognome` }));
    const src = many.map((m) => m.text).join(", ") + " e 11 minuti [1].";
    expect(placedMarks(src, [...many, { text: "11", within: src.replace(" [1]", "") }]).every(Boolean)).toBe(true);
    const html = renderToStaticMarkup(<Markdown source={src} marks={[...many, { text: "11" }]} mark={(k, c, key) => <mark key={key} data-k={k}>{c}</mark>} />);
    expect(html).toContain('<mark data-k="12">11</mark>');
  });

  it("without a renderer the marks stay plain underlines", () => {
    expect(renderToStaticMarkup(<Markdown source={source} marks={marks} />)).toContain('<mark class="check-mark">Marco Bellandi</mark>');
  });
});
