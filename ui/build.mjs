import {build} from "esbuild";
import {execFileSync} from "node:child_process";
import {createRequire} from "node:module";
import {randomUUID} from "node:crypto";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {rm} from "node:fs/promises";
import {readFile,writeFile,mkdir} from "node:fs/promises";
let bundled;
try {
const result=await build({nodePaths:[join(import.meta.dirname,"node_modules")],entryPoints:["src/panel.js"],bundle:true,write:false,minify:true,platform:"browser",format:"iife",target:"es2022",legalComments:"none"});
bundled=result.outputFiles[0].text;
} catch(error){
  if(error.code!=="EPERM"||process.platform!=="win32")throw error;
  // Restricted Windows sessions can run the CLI with inherited handles.
  const executable=createRequire(import.meta.url).resolve(`@esbuild/win32-${process.arch}/esbuild.exe`);
  const output=join(tmpdir(),`panel-${randomUUID()}.js`);
  try{
    execFileSync(executable,["src/panel.js","--bundle","--minify","--platform=browser","--format=iife","--target=es2022","--legal-comments=none",`--outfile=${output}`],{stdio:"inherit"});
    bundled=await readFile(output,"utf8");
  }finally{await rm(output,{force:true});}
}
const template=await readFile("src/panel.html","utf8");
const script=bundled.replace(/<\/script/gi,"<\\/script");
await mkdir("dist",{recursive:true});
await writeFile("dist/panel.html",template.replace("/*__BUNDLE__*/",()=>script));
