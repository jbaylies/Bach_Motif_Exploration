// Build self-contained scores so the browser only downloads the selected excerpt.
import { readFileSync, writeFileSync, mkdirSync, readdirSync } from "node:fs";
import { join } from "node:path";
import createModule from "verovio/wasm";
import { VerovioToolkit } from "verovio/esm";

const [, , input, output] = process.argv;
mkdirSync(output, { recursive: true });
const toolkit = new VerovioToolkit(await createModule());
toolkit.setOptions({
  header: "none", footer: "none", font: "Bravura",
  adjustPageHeight: true, adjustPageWidth: true,
  pageWidth: 1960, pageHeight: 10000, scale: 55,
  pageMarginTop: 32, pageMarginBottom: 32,
  pageMarginLeft: 32, pageMarginRight: 32,
  spacingLinear: 0.38, spacingNonLinear: 0.6,
  svgFormatRaw: true, svgViewBox: true, xmlIdChecksum: true,
  removeIds: true, mnumInterval: 0
});
for (const filename of readdirSync(input)) {
  const mei = readFileSync(join(input, filename), "utf8");
  if (!toolkit.loadData(mei) || toolkit.getPageCount() !== 1) {
    throw new Error(`Failed to lay out ${filename}`);
  }
  // Give each image a natural size so short scores do not expand to fill the viewport.
  const svg = toolkit.renderToSVG(1).replace(
    /^<svg viewBox="0 0 (\d+) (\d+)"/,
    '$& width="$1" height="$2"'
  );
  for (const letter of "BACH") {
    if (svg.split(`>${letter}<`).length !== 2) {
      throw new Error(`Expected a single ${letter} in ${filename}`);
    }
  }
  writeFileSync(join(output, filename.replace(".mei", ".svg")), svg);
}
