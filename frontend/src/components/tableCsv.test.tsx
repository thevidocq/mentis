import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Markdown } from "./Markdown";
import { cellText, csvFileName, toCsv } from "./tableCsv";

// 0.11.3: a table of an answer downloads as CSV, as shown, ready for Excel in Italian.
describe("table CSV", () => {
  it("keeps the text shown, without source marks, links or emphasis", () => {
    expect(cellText("334 611 6258 [1]")).toBe("334 611 6258");
    expect(cellText("**Tier 0** [2][3]")).toBe("Tier 0");
    expect(cellText("[ALP-FS01](https://x.example/a) *file server*")).toBe("ALP-FS01 file server");
    expect(cellText("a3b3:1")).toBe("ab");
  });

  it("writes semicolons, quotes and a BOM, and defuses formulas", () => {
    const csv = toCsv([["Cliente", "Nota"], ["Alpina; Foods", 'detto "P1"'], ["=HYPERLINK(\"x\")", "+39 334 611"], ["-5", "@x"]]);
    expect(csv.startsWith("﻿")).toBe(true);
    expect(csv.split("\r\n")).toEqual([
      "﻿Cliente;Nota",
      '"Alpina; Foods";"detto ""P1"""',
      `"'=HYPERLINK(""x"")";'+39 334 611`,
      "-5;'@x",
      "",
    ]);
  });

  it("names the file after the customer and the day", () => {
    expect(csvFileName("Marche Sanità", new Date(2026, 11, 12))).toBe("mentis_marche-sanita_2026-12-12.csv");
    expect(csvFileName("customers", new Date(2026, 0, 5), 1)).toBe("mentis_customers_2026-01-05_2.csv");
  });

  it("shows the button on answers' tables only", () => {
    const src = "Intro\n\n| A | B |\n|---|---|\n| 1 | 2 |\n";
    expect(renderToStaticMarkup(<Markdown source={src} />)).not.toContain("table-dl");
    const html = renderToStaticMarkup(<Markdown source={src + "\n| C |\n|---|\n| 3 |\n"} tables={{ label: "Alpina Foods", when: new Date() }} />);
    expect(html.match(/aria-label="Download CSV"/g)).toHaveLength(2);
  });
});
