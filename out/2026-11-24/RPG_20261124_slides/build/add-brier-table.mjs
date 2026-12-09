import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const base='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides';
const build=base+'/build/brier-summary';
const runtime='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies';
const {Presentation,PresentationFile,FileBlob}=await import(pathToFileURL(runtime+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
await fs.mkdir(build,{recursive:true});
await fs.copyFile(base+'/deliverables/進捗報告_1125_実験結果更新版_v3.pptx',build+'/source-v3.pptx');
const source=await PresentationFile.importPptx(await FileBlob.load(build+'/source-v3.pptx'));
for(const i of [12,13])await fs.writeFile(build+`/source-slide-${i+1}.png`,new Uint8Array(await(await source.export({slide:source.slides.items[i],format:'png',scale:1})).arrayBuffer()));
const data=JSON.parse(await fs.readFile('C:/Users/tatsu/Master-Research/out/RPG_20261125_ofat/results.json','utf8'));
const env3=JSON.parse(await fs.readFile('C:/Users/tatsu/Master-Research/out/RPG_20261125_complex_hp/results.json','utf8'));
const counts=JSON.parse(await fs.readFile('C:/Users/tatsu/Master-Research/out/RPG_20261125_hp_round/results.json','utf8'));
data[data.findIndex(r=>r.tag==='env_complex')]={...env3,tag:'env_complex'};
for(const n of [2,3])data[data.findIndex(r=>r.tag===`enemy${n}`)]={...counts.find(r=>r.enemies===n),tag:`enemy${n}`};
const specs=[['baseline','基本設定（3図で共通）'],['env_simple','環境①：通常攻撃のみ'],['env_complex','環境③：素早さ・蘇生'],['enemy2','敵2体（HP2,400 × 2）'],['enemy3','敵3体（HP1,800 × 3）'],['actions2','行動②：＋防御・強攻撃'],['actions3','行動③：＋回復・自己強化']];
const metrics=['hp','ltd2','time'];
const vals=[['条件','HP比率差','LTD2','撃破時間差'],...specs.map(([tag,label])=>[label,...metrics.map(k=>data.find(r=>r.tag===tag).brier[k].toFixed(4))])];
const p=Presentation.create({slideSize:{width:1280,height:720}});
const s=p.slides.add();s.background.fill='#FFFFFF';
function text(v,x,y,w,h,size=20,bold=false,color='#000000'){
 const sh=s.shapes.add({geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});sh.text=v;sh.text.style={fontSize:`${size}pt`,typeface:'Meiryo',bold,color};
}
text('結果',35,22,1080,42);
text('15',1175,18,75,45);
s.shapes.add({geometry:'line',position:{left:30,top:67,width:1220,height:0},line:{fill:'#606060',width:1}});
text('Brier誤差の比較',35,90,1210,65,30,true);
const t=s.tables.add({rows:8,columns:4,left:65,top:185,width:1150,height:400,columnWidths:[500,216,217,217],values:vals});
t.borders.assign({fill:'#AAAAAA',width:.7,style:'solid'});
for(let r=0;r<8;r++)for(let c=0;c<4;c++){
 const cell=t.getCell(r,c);cell.fill=r===0?'#E7E7E7':'#FFFFFF';cell.text.style={typeface:'Meiryo',fontSize:'20pt',color:'#000000',bold:r===0};
}
for(let r=1;r<8;r++){
 const tag=specs[r-1][0];
 if(data.find(r=>r.tag===tag).saturated){
  for(let c=0;c<4;c++){t.getCell(r,c).fill='#F2F2F2';t.getCell(r,c).text.style={color:'#666666'};}
 }else{
  const min=Math.min(...vals[r].slice(1).map(Number));
  for(let c=1;c<4;c++)if(Number(vals[r][c])===min){t.getCell(r,c).fill='#DCEEE5';t.getCell(r,c).text.style={bold:true,color:'#185C42'};}
 }
}
text('小さいほど良い。同じ行の中で比較。緑：最小値',75,610,1130,43,15);
s.speakerNotes.text='直前3枚の最新版の掲載画像に対応。画像ハッシュによりRPG_20261125_complex_hp/png/01_environment_boss_hp3000.png、RPG_20261125_hp_round/png/01_enemy_count_round.png、RPG_20261125_ofat/png/03_enemy_actions.pngと一致を確認。基本設定は共通なので7条件に集約。出典：out/RPG_20261125_ofat/results.json、out/RPG_20261125_complex_hp/results.json、out/RPG_20261125_hp_round/results.jsonおよび各条件のheldout_predictions.csv。Brierは各継続の二値勝敗への二乗誤差、各状態等重み、4桁表示。環境③はボスHP3,000、敵2体は各HP2,400、敵3体は各HP1,800。全条件で勝率は非一定。緑は行内の点推定の最小値であり、有意差を意味しない。';
await fs.writeFile(build+'/table.png',new Uint8Array(await(await p.export({slide:s,format:'png',scale:1})).arrayBuffer()));
await(await PresentationFile.exportPptx(p)).save(build+'/table-only.pptx');
await fs.writeFile(build+'/values.json',JSON.stringify({values:vals,sourceRows:specs.map(([tag])=>data.find(r=>r.tag===tag))},null,2));
console.log('TABLE READY');

