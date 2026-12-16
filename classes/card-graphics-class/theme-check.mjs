import { readFileSync } from "node:fs";
import { assert, load } from "./runtime.mjs";
import { installThemeDouble } from "./theme-double.mjs";

export async function exercise(kind) {
  installThemeDouble();
  const module = await load("web/index.ts");
  const fixtures = JSON.parse(readFileSync(new URL("./fixtures/consumers.json", import.meta.url), "utf8"));
  let checks = 0;
  for (const item of fixtures.cases) {
    const tokens = structuredClone(fixtures.bases[item.base]);
    tokens.colour.extra = item.extra;
    const original = structuredClone(tokens);
    if (kind === "card") {
      if (item.errors.length) {
        assert.throws(() => module.cardColours(tokens), error => {
          assert.equal(error.name, "UnreadableCardTheme");
          assert.equal(error.code, 1);
          assert.deepEqual(error.data, item.errors);
          return true;
        });
      } else {
        assert.deepEqual(module.cardColours(tokens), item.card);
      }
    } else {
      assert.deepEqual(module.tableColours(tokens), item.table);
    }
    assert.deepEqual(tokens, original);
    checks += 2;
  }
  console.log(`${checks} independent ${kind} theme assertions passed`);
}
