// Writes the Gradle project (settings, build files, manifest, launcher icon, the Gradle wrapper) for the design with
// android-host's renderer and installed settings. Run `node generate-project.ts`, then build from generated-project/.
// The server address is the design's; `./gradlew assembleDebug -PserverUrl=<address>` builds against another one (an emulator
// reaches this Mac's localhost as http://10.0.2.2:<port>).
import { cpSync, existsSync, lstatSync, mkdirSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { androidHostSettings, renderAndroid, writeAndroid, writeWrapper, type DependencyFiles } from "../components/android-host/server/index.ts";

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
// Every installed component's Kotlin sources and resources join the application.
const componentFolders = readdirSync(components).filter((name) => has(`${name}/android/src/main/java`)).sort().map((name) => `../../components/${name}/android`);
const video = has("video-calls/android/src/main/java");
const project = new URL("./generated-project/", import.meta.url);
for (const relative of ["", "app", "app/src"]) {
  const target = new URL(relative, project);
  const info = lstatSync(fileURLToPath(target).replace(/[\\/]+$/, ""), { throwIfNoEntry: false });
  if (info && (!info.isDirectory() || info.isSymbolicLink())) {
    throw new Error("Generated project source folders must be ordinary directories");
  }
}
mkdirSync(project, { recursive: true });
const here = fileURLToPath(project);
const dependencyRoot = new URL(`./dependency-locks/${video ? 'video' : 'no-video'}/`, import.meta.url);
const inventory: { path: string; digest: string }[] = JSON.parse(readFileSync(new URL('inventory.json', dependencyRoot), 'utf8'));
const dependencyPaths = ['buildscript-gradle.lockfile', 'app/buildscript-gradle.lockfile', 'app/gradle.lockfile', 'gradle/verification-metadata.xml'];
if (inventory.length !== dependencyPaths.length || new Set(inventory.map(item => item.path)).size !== inventory.length || inventory.some(item => !dependencyPaths.includes(item.path))) throw new Error('invalid Android dependency inventory');
const dependencyFiles = Object.fromEntries(inventory.map(item => {
  const raw = readFileSync(new URL(item.path, dependencyRoot));
  if (createHash('sha256').update(raw).digest('hex') !== item.digest) throw new Error(`Android dependency digest mismatch: ${item.path}`);
  return [item.path, raw.toString('utf8')];
})) as DependencyFiles;
rmSync(new URL("app/src/", project), { recursive: true, force: true });
cpSync(new URL("./app/src/", import.meta.url), new URL("app/src/", project), { recursive: true });
writeWrapper(here, dependencyFiles);
writeAndroid(here, renderAndroid(androidHostSettings, {
  fonts: fontFiles(resolvedTheme, "android"),
  appearance: { scheme: resolvedTheme.scheme, background: appearance.background },
  componentFolders,
  applicationRoot: "../..",
  namespace: "app.ourapps.ourpoker",
  // LiveKit's audio switch is published on JitPack.
  repositories: video ? ["https://jitpack.io"] : [],
  buildConfigStrings: [{ name: "SERVER_URL", property: "serverUrl", value: "{{serverAddress}}" }],
  kotlinSerialization: true,
  activityName: "app.ourapps.ourpoker.MainActivity",
  orientation: "portrait",
  allowCleartext: true,
  signingPrefix: "{{signingEnvironmentPrefix}}",
  permissions: ["android.permission.INTERNET", ...(video ? ["android.permission.CAMERA", "android.permission.RECORD_AUDIO", "android.permission.MODIFY_AUDIO_SETTINGS"] : [])],
  cameraOptional: video,
  dependencies: [
    "androidx.compose.material:material-icons-extended:1.7.8",
    "androidx.lifecycle:lifecycle-viewmodel-compose:2.10.0",
    "com.squareup.okhttp3:okhttp:4.12.0",
    "org.jetbrains.kotlinx:kotlinx-serialization-json:1.11.0",
    "org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2",
    ...(video ? ["io.livekit:livekit-android:2.29.0", "io.livekit:livekit-android-compose-components:2.4.2"] : []),
  ],
  testDependencies: ["junit:junit:4.13.2"],
}));
// The string resources of the design's languages only: the installed ones (strings/values*) hold all four.
const languages = "{{languages}}".split(" ");
for (const code of ["en", "fr", "de", "es"]) {
  const folder = code === "en" ? "values" : `values-${code}`;
  const target = new URL(`app/src/main/res/${folder}/strings.xml`, project);
  if (languages.includes(code)) {
    mkdirSync(new URL(`app/src/main/res/${folder}/`, project), { recursive: true });
    cpSync(new URL(`./strings/${folder}/strings.xml`, import.meta.url), target);
  }
  else rmSync(target, { force: true });
}
console.log(`Android generated-project/ written with ${componentFolders.length} component folders${video ? " and LiveKit" : ""}, languages ${languages.join(" ")}`);
