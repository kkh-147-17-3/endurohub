// Sync the canonical artwork to the two independent deployment packages.
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { Resvg } from '@resvg/resvg-js';

const web = new URL('../static/', import.meta.url);
const blog = new URL('../../wordpress/endurohub-blog/assets/brand/', import.meta.url);
const source = name => readFile(new URL('../../brand/SVG/endurohub-' + name + '.svg', import.meta.url));
const save = (base, name, data) => writeFile(new URL(name, base), data);
await mkdir(new URL('brand/', web), { recursive: true });
await mkdir(blog, { recursive: true });
const symbol = await source('symbol-color');
const logo = await source('logo-color');
await save(web, 'brand/endurohub-logo-color.svg', logo);
await save(web, 'brand/endurohub-logo-reverse.svg', await source('logo-reverse'));
await save(blog, 'endurohub-logo-color.svg', logo);
for (const dir of [web, blog]) await save(dir, 'favicon.svg', symbol);

const icons = new Map();
for (const size of [16, 32, 48, 96, 180, 192, 512]) {
    const png = new Resvg(symbol, { font: { loadSystemFonts: false }, fitTo: { mode: 'width', value: size } }).render().asPng();
    icons.set(size, png);
    await save(web, 'favicon-' + size + '.png', png);
    if ([32, 192, 512].includes(size)) await save(blog, 'favicon-' + size + '.png', png);
}
await save(web, 'favicon.png', icons.get(32));
await save(web, 'favicon-16x16.png', icons.get(16));

// iOS flattens transparent pixels. Supply an opaque background and safe inset.
const inset = symbol.toString().replace('<svg ', '<svg x="18" y="18" ')
    .replace('width="480" height="480"', 'width="144" height="144"');
const apple = new Resvg(`<svg xmlns="http://www.w3.org/2000/svg" width="180" height="180">${inset}</svg>`,
    { background: '#101B22', font: { loadSystemFonts: false } }).render().asPng();
for (const dir of [web, blog]) await save(dir, 'apple-touch-icon.png', apple);

// ICO directory followed by the three PNG frames.
const sizes = [16, 32, 48];
const header = Buffer.alloc(6 + 16 * sizes.length);
header.writeUInt16LE(1, 2);
header.writeUInt16LE(sizes.length, 4);
let offset = header.length;
for (const [i, size] of sizes.entries()) {
    const entry = 6 + 16 * i;
    header[entry] = header[entry + 1] = size;
    header.writeUInt16LE(1, entry + 4);
    header.writeUInt16LE(32, entry + 6);
    header.writeUInt32LE(icons.get(size).length, entry + 8);
    header.writeUInt32LE(offset, entry + 12);
    offset += icons.get(size).length;
}
await save(web, 'favicon.ico', Buffer.concat([header, ...sizes.map(size => icons.get(size))]));
