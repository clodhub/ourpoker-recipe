import { installThemeDouble } from "./theme-double.mjs";
import { exercise } from "./theme-check.mjs";
installThemeDouble();
await import("./model-check.mjs");
await exercise("table");
