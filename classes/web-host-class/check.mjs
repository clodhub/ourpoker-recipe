import { assert, load } from './runtime.mjs';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
const m = await load('server/index.ts');
const settings = { applicationId: 'class-demo', applicationName: 'Class Demo', shortName: 'Demo', themeColour: 'primary', backgroundColour: 'background', iconPath: 'icon', webAddress: 'https://example.org' };
const resolved = m.validateSettings(settings, { primary: '#123456', background: '#ffffff' });
const text = m.renderManifest(resolved);
const manifest = JSON.parse(text);
assert.equal(manifest.name, 'Class Demo');
assert.equal(manifest.theme_color, '#123456');
assert.equal(manifest.background_color, '#ffffff');
assert.equal(m.renderManifest(resolved), text);
assert.throws(() => m.validateSettings({ ...settings, applicationId: '../bad' }));
assert.ok(m.headTags(resolved).some(tag => tag.attrs?.rel === 'manifest'));
assert.ok(!m.headTags(resolved, false).some(tag => tag.attrs?.rel === 'manifest'));
assert.throws(() => m.headTags(resolved, true, { scheme: 'system' }));
const directory = mkdtempSync(join(tmpdir(), 'web-font-class-'));
try {
  mkdirSync(join(directory, 'web'));
  mkdirSync(join(directory, 'components/theme/fonts'), { recursive: true });
  const fontBytes = Buffer.from([0, 1, 2, 3]);
  const licenceBytes = Buffer.from('Example supplied font licence\n');
  const digest = value => createHash('sha256').update(value).digest('hex');
  writeFileSync(join(directory, 'components/theme/fonts/demo.woff2'), fontBytes);
  writeFileSync(join(directory, 'components/theme/fonts/OFL.txt'), licenceBytes);
  const font = { source: 'components/theme/fonts/demo.woff2', destination: 'fonts/demo.woff2', digest: digest(fontBytes),
    licence: { source: 'components/theme/fonts/OFL.txt', destination: 'fonts/OFL.txt', digest: digest(licenceBytes) } };
  const options = { root: join(directory, 'web'), settings, colours: { primary: '#123456', background: '#ffffff' },
    scheme: 'light', fontCss: '@font-face{font-family:Example;src:url("./fonts/demo.woff2")}', fonts: [font] };
  for (const mode of ['production', 'desktop']) {
    const config = m.webHostConfig({ ...options, mode });
    const tags = config.plugins[0].transformIndexHtml.handler('').tags;
    assert.ok(tags.some(tag => tag.attrs?.name === 'color-scheme' && tag.attrs.content === 'light'));
    assert.ok(tags.some(tag => tag.attrs?.href === './theme-fonts.css'));
    const files = {};
    config.plugins[0].generateBundle.call({ emitFile(file) { files[file.fileName] = file.source; return file.fileName; } });
    assert.deepEqual(Buffer.from(files[font.destination]), fontBytes);
    assert.deepEqual(Buffer.from(files[font.licence.destination]), licenceBytes);
    assert.equal(files['theme-fonts.css'], options.fontCss);
    assert.equal(Object.hasOwn(files, 'manifest.webmanifest'), mode !== 'desktop');
  }
  for (const fonts of [null, [font, font], [{ ...font, source: '../demo.woff2' }],
    [{ ...font, digest: '0'.repeat(64) }], [{ ...font, licence: {} }]]) {
    assert.throws(() => m.webHostConfig({ ...options, mode: 'production', fonts }));
  }
  writeFileSync(join(directory, font.source), Buffer.from('changed'));
  assert.throws(() => m.webHostConfig({ ...options, mode: 'production' }));
} finally {
  rmSync(directory, { recursive: true, force: true });
}
