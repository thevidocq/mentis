/** Moves within the documents page (0.9.3). Every move counts; `later()` takes a mark before awaiting
 * (an upload, a link read, a publish) and the move it returns happens only if nothing moved since,
 * so a slow reply never undoes where the person went in the meantime. */
export function createMoves(go: (id: string | null) => void) {
  let count = 0;
  const move = (id: string | null) => { count += 1; go(id); };
  const mark = () => { count += 1; };   // a move made another way (opening the editor)
  const later = () => { const at = count; return (id: string | null) => { if (count === at) move(id); }; };
  return { move, mark, later };
}
