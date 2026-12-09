import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const base='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides',build=base+'/build/update-v3';
const runtime='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies';
process.env.RUNTIME_NODE_MODULES=runtime+'/node/node_modules';
const skill='C:/Users/tatsu/.codex/plugins/cache/openai-primary-runtime/presentations/26.1116.12020/skills/presentations';
const {PresentationFile,FileBlob}=await import(pathToFileURL(runtime+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
const {finalizePresentation}=await import(pathToFileURL(skill+'/container_tools/artifact_tool_utils.mjs').href);
const p=await PresentationFile.importPptx(await FileBlob.load(build+'/equation.pptx'));
await fs.mkdir(build+'/output',{recursive:true}); await fs.mkdir(build+'/render',{recursive:true});
for(const [i,s]of p.slides.items.entries())await fs.writeFile(build+`/render/slide-${String(i+1).padStart(2,'0')}.png`,new Uint8Array(await(await p.export({slide:s,format:'png',scale:1})).arrayBuffer()));
const tables=p.slides.items.flatMap((s,i)=>s.tables.items.length?[i+1]:[]),charts=p.slides.items.flatMap((s,i)=>s.charts.items.length?[i+1]:[]);
const result=await finalizePresentation({workspaceDir:base,candidatePath:build+'/equation.pptx',finalPath:build+'/output/validated.pptx',pythonExecutable:runtime+'/python/python.exe',integrityValidatorPath:skill+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:skill+'/container_tools/inspect_presentation_layout_geometry.py',layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit',...tables.flatMap(n=>['--require-native-table-slide',String(n)])],explicitTotalSlideCount:39,requiredNativeTableOwnerSlides:tables,requiredNativeChartOwnerSlides:charts,materializeLiteralChartWorkbooks:true,verifyArtifactToolImport:true,receiptPath:build+'/validation.json'});
console.log('Validated',result.finalPath);


