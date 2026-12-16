// Writes the Xcode project description (project.yml, the Info.plist files, export options) for the design's Apple
// targets with apple-host's renderer and installed settings. Run `node generate-project.ts`, then build from
// generated-project/. SERVER_ADDRESS replaces the server address the design was installed with.
import { cpSync, existsSync, lstatSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { appleHostSettings, renderApple, writeApple } from "../components/apple-host/server/index.ts";

import { tokens, fontFiles, shellAppearance } from "../components/theme/server/index.ts";
import { registerHooks } from "node:module";
registerHooks({ load(url, context, next) {
  return url.endsWith(".css") ? { format: "module", source: "export {};", shortCircuit: true } : next(url, context);
} });
const { cardColours } = await import("../components/card-graphics/web/index.ts");
const resolvedTheme = tokens();
cardColours(resolvedTheme);
const appearance = shellAppearance(resolvedTheme);

const components = new URL("../components/", import.meta.url);
const has = (path: string) => existsSync(new URL(path, components));
// Every installed component's Swift sources join the application's module; apple-host adds its own.
const componentSources = readdirSync(components).filter((name) => name !== "apple-host" && has(`${name}/apple/Sources`)).sort().map((name) => `../../components/${name}/apple/Sources`);
const video = has("video-calls/apple/Sources");
const project = new URL("./generated-project/", import.meta.url);
for (const relative of ["", "OurPoker", "OurPokerTV", "OurPokerTests", "OurPokerUITests", "VerificationSupport"]) {
  const target = new URL(relative, project);
  const info = lstatSync(fileURLToPath(target).replace(/[\\/]+$/, ""), { throwIfNoEntry: false });
  if (info && (!info.isDirectory() || info.isSymbolicLink())) {
    throw new Error("Generated project source folders must be ordinary directories");
  }
}
mkdirSync(project, { recursive: true });
for (const folder of ["OurPoker", "OurPokerTV", "OurPokerTests", "OurPokerUITests", "VerificationSupport"]) {
  const source = new URL(`./${folder}/`, import.meta.url);
  const target = new URL(`${folder}/`, project);
  rmSync(target, { recursive: true, force: true });
  if (existsSync(source)) cpSync(source, target, { recursive: true });
}
const { files, message } = renderApple(appleHostSettings, {
  fonts: fontFiles(resolvedTheme, "apple"),
  appearance: { scheme: resolvedTheme.scheme, background: appearance.background },
  applicationRoot: "../..",
  componentSources,
  packages: video ? [{ name: "LiveKit", url: "https://github.com/livekit/client-sdk-swift", from: "2.18.0" }] : [],
  serverAddress: process.env.SERVER_ADDRESS ?? "{{serverAddress}}",
  signingPrefix: "{{signingEnvironmentPrefix}}",
  appCategory: "public.app-category.card-games",
  cameraUsage: "Shows your face to the other players at the table.",
  microphoneUsage: "Lets the other players hear you.",
});
writeApple(fileURLToPath(project), files);
if (video) {
  const dependencyRoot = new URL('./dependency-locks/', import.meta.url);
  const inventory = JSON.parse(readFileSync(new URL('inventory.json', dependencyRoot), 'utf8'));
  if (!Array.isArray(inventory) || inventory.length !== 1 || inventory[0].path !== 'Package.resolved') throw new Error('invalid Apple dependency inventory');
  const source = new URL('Package.resolved', dependencyRoot);
  if (createHash('sha256').update(readFileSync(source)).digest('hex') !== inventory[0].digest) throw new Error('Apple dependency digest mismatch');
  const target = new URL('OurPoker.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/', project);
  mkdirSync(target, { recursive: true });
  cpSync(source, new URL('Package.resolved', target));
}
// The string catalogue with the design's languages only: the installed one holds all four.
const languages = "{{languages}}".split(" ");
const catalogue = JSON.parse(readFileSync(new URL("./strings/Localizable.xcstrings", import.meta.url), "utf8"));
for (const entry of Object.values(catalogue.strings) as { localizations: Record<string, unknown> }[]) {
  for (const code of Object.keys(entry.localizations)) if (!languages.includes(code)) delete entry.localizations[code];
}
mkdirSync(new URL("OurPoker/Resources/", project), { recursive: true });
writeFileSync(new URL("OurPoker/Resources/Localizable.xcstrings", project), JSON.stringify(catalogue, null, 2) + "\n");
console.log(`${message} Languages: ${languages.join(" ")}.`);
