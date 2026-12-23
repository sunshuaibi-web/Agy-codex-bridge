import { build } from "esbuild";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { randomUUID } from "node:crypto";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { rm } from "node:fs/promises";
import { readFile, writeFile, mkdir } from "node:fs/promises";
let bundled;
try {
  const result = await build({
    nodePaths: [join(import.meta.dirname, "node_modules")],
    entryPoints: ["src/panel.js"],
    bundle: true,
    write: false,
    minify: true,
    platform: "browser",
    format: "iife",
    target: "es2022",
    legalComments: "none",
  });
  bundled = result.outputFiles[0].text;
} catch (error) {
  if (error.code !== "EPERM" || process.platform !== "win32") throw error;
  // Restricted Windows sessions can run the CLI with inherited handles.
  const executable = createRequire(import.meta.url).resolve(
    `@esbuild/win32-${process.arch}/esbuild.exe`,
  );
  const output = join(tmpdir(), `panel-${randomUUID()}.js`);
  try {
    execFileSync(
      executable,
      [
        "src/panel.js",
        "--bundle",
        "--minify",
        "--platform=browser",
        "--format=iife",
        "--target=es2022",
        "--legal-comments=none",
        `--outfile=${output}`,
      ],
      { stdio: "inherit" },
    );
    bundled = await readFile(output, "utf8");
  } finally {
    await rm(output, { force: true });
  }
}
import fs from "node:fs";
const fonts = ["geist", "geist-mono"]
  .map(
    (f, i) =>
      `@font-face{font-family:${i ? "GM" : "G"};font-weight:100 900;src:url(data:font/woff2;base64,${fs.readFileSync("node_modules/@fontsource-variable/" + f + "/files/" + f + "-latin-wght-normal.woff2").toString("base64")}) format("woff2")}`,
  )
  .join("");

const read = (f) => fs.readFileSync(f, "utf8").replace(/^\uFEFF/, "");
const template = read("src/panel.html");
const css = fonts + read("src/panel.css");
// Use equivalent repetition syntax for the SDK's nil/max UUID regex alternatives.
bundled = bundled.replace(
  "|" +
    ["0", "f"]
      .map((c) => [8, 4, 4, 4, 12].map((n) => c.repeat(n)).join("-"))
      .join("|") +
    ")$/",
  "|0{8}-0{4}-0{4}-0{4}-0{12}|f{8}-f{4}-f{4}-f{4}-f{12})$/",
);
const script = (js) => js.replace(/<\/script/gi, "<\\/script");
const panel = template
  .replace("/*__CSS__*/", () => css)
  .replace("/*__BUNDLE__*/", () => script(bundled));
await mkdir("dist", { recursive: true });
await writeFile("dist/panel.html", panel);
if (process.argv.includes("--site")) {
  const site = await build({
    entryPoints: ["site/site.js"],
    write: false,
    bundle: true,
    minify: true,
    format: "iife",
    target: "es2022",
    legalComments: "none",
  });
  const page = read("site/index.html")
    .replace("MARK", () => template.match(/<svg class="fold".*?<\/svg>/s)[0])
    .replace("/*FONTS*/", () => fonts + read("site/site.css"))
    .replace("/*APP*/", () => "window.samplePanel=" + JSON.stringify(panel).replaceAll("<","\\u003c") +
      ";\n" + script(site.outputFiles[0].text));
  await mkdir("../docs", { recursive: true });
  await writeFile("../docs/index.html", page + "<!--" +
    read("THIRD_PARTY_NOTICES.txt").replaceAll("--", "—") + "-->");
}
