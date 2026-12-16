import type { BackgroundInstance, Scene } from "../../components/animated-background/web/index";
import { applyTokens, renderCss, tokens, type Tokens } from "../../components/theme/web/index";
import { tableColours } from "../../components/table-layout/web/index";

type Look = { scene: Scene };
export const LOOKS: Record<string, Look> = {
  casino: { scene: { anchor: 0.5, fronts: [], glyphs: "♠♥♦♣" } },
  home: { scene: { anchor: 1, fronts: [], glyphs: "♠♥♦♣" } },
};
const installed = tokens();
export const tokensFor = (_room: string): Tokens => installed;
const stylesheet = document.createElement("style");
stylesheet.textContent = renderCss(installed);
document.head.append(stylesheet);

let shown = "";
export function showRoom(bg: BackgroundInstance, room: string) {
  const id = LOOKS[room] ? room : "casino";
  if (id === shown) return;
  shown = id;
  bg.setTokens(installed);
  bg.setScene(LOOKS[id].scene);
  applyTokens(installed, document.documentElement);
  const felt = tableColours(installed);
  document.documentElement.style.setProperty("--app-table", felt.table);
  document.documentElement.style.setProperty("--app-table-edge", felt.tableEdge);
}
