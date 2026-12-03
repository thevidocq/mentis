import { describe, expect, it } from "vitest";
import { createMoves } from "./moves";

// 0.9.3: closing the editor reloaded the list and only then moved, undoing a draft opened meanwhile.
describe("moves after awaiting", () => {
  it("happen only if the person did not move meanwhile", () => {
    const seen: (string | null)[] = [];
    const m = createMoves((id) => seen.push(id));
    const after = m.later();
    m.move("draft");          // the person opens a draft while the list reloads
    after("new-doc");         // the late move is dropped
    expect(seen).toEqual(["draft"]);
    const again = m.later();
    again("new-doc");         // nothing moved: it happens
    expect(seen).toEqual(["draft", "new-doc"]);
    const third = m.later();
    m.mark();                 // the editor opened another way
    third("x");
    expect(seen).toEqual(["draft", "new-doc"]);
  });
});
