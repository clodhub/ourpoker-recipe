import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import * as reference from "./reference.mjs";

const fixtures = JSON.parse(readFileSync(new URL("./fixtures/consumers.json", import.meta.url), "utf8"));
export const tokens = () => structuredClone(fixtures.bases[0]);
export const extraColour = reference.extraColour;
export const contrastRatio = reference.contrast;
export const colourOver = (foreground, background) => reference.hexOf(reference.over(foreground, background));
export const colourMix = (first, second, amount) => reference.hexOf(reference.mix(first, second, amount));
export const withLightness = (colour, lightness) => reference.hexOf(reference.withLightness(colour, lightness));

export function installThemeDouble() {
  registerHooks({ resolve(specifier, context, next) {
    if (specifier === "../../theme/web/index.ts") {
      return { url: import.meta.url, shortCircuit: true };
    }
    return next(specifier, context);
  } });
}
