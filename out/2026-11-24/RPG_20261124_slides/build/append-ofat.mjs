import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const base='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides',build=base+'/build/ofat';
const runtime='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies';
const {PresentationFile,FileBlob}=await import(pathToFileURL(runtime+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
const source=base+'/deliverables/進捗報告_1125_実験結果更新版_v3.pptx';
await fs.mkdir(build+'/render',{recursive:true});
await fs.copyFile(source,build+'/source-v3.pptx');
const p=await PresentationFile.importPptx(await FileBlob.load(source));
const sources=JSON.parse(await fs.readFile('C:/Users/tatsu/Master-Research/out/RPG_20261125_ofat/results.json','utf8'));
const spec=[['RPG環境の比較',['env_simple','baseline','env_complex'],['①単純','②基本','③複雑']],['敵人数の比較',['baseline','enemy2','enemy3'],['敵1体','敵2体','敵3体']],['敵行動の比較',['baseline','actions2','actions3'],['単体攻撃','＋防御\n・強攻撃','＋回復\n・強化']]];
const keys=['hp','ltd2','time'],labels=['HP比率差','LTD2','撃破時間差'],colors=['#477BB5','#B0801F','#328866'];
function text(s,v,x,y,w,h,size=20,bold=false,color='#000000'){
 const t=s.shapes.add({geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});t.text=v;t.text.style={fontSize:`${size}pt`,typeface:'Meiryo',bold,color};
}
for(const[title,tags,rowlabels]of spec){
 const s=p.slides.add({width:1280,height:720,background:{fill:'#FFFFFF'}});
 text(s,title,35,20,1100,60,30,true);
 labels.forEach((v,k)=>text(s,v,155+k*365,95,340,40,20,true,colors[k]));
 for(let r=0;r<3;r++){
  const data=(await fs.readFile(`C:/Users/tatsu/Master-Research/out/RPG_20261125_ofat/${tags[r]}/heldout_predictions.csv`,'utf8')).trim().split(/\r?\n/);
  const headers=data.shift().split(',');const rows=data.map(line=>Object.fromEntries(line.split(',').map((v,i)=>[headers[i],v])));
  text(s,rowlabels[r],15,195+r*168,138,100,20,true);
  for(let k=0;k<3;k++){
   s.charts.add('scatter',{position:{left:145+k*365,top:140+r*168,width:360,height:165},
    series:[{name:labels[k],xValues:rows.map(x=>Number((+x['predicted_win_'+keys[k]]).toFixed(10))),values:rows.map(x=>+x.win_rate),fill:colors[k],marker:{symbol:'circle',size:2,fill:colors[k]},line:{fill:'none',width:0}},{name:'一致線',xValues:[0,1],values:[0,1],marker:{symbol:'none'},line:{fill:'#777777',width:1}}],
    hasLegend:false,scatterOptions:{style:'lineWithMarkers'},
    xAxis:{min:0,max:1.12,majorUnit:.5,numberFormatCode:'0%',textStyle:{typeface:'Meiryo',fontSize:'15pt'}},
    yAxis:{min:0,max:1.12,majorUnit:.5,numberFormatCode:'0%',textStyle:{typeface:'Meiryo',fontSize:'15pt'},majorGridlines:{fill:'#DDDDDD',width:.5}},chartFill:'#FFFFFF',plotAreaFill:'#FFFFFF'});
  }
 }
 text(s,'横軸：有利度からの予測勝率　　縦軸：64回継続による推定勝率',155,669,1100,42,20);
 s.speakerNotes.text=JSON.stringify({design:'one factor at a time; shared baseline; 7 unique conditions',conditions:tags.map(tag=>sources.find(x=>x.tag===tag)),source:'out/RPG_20261125_ofat/protocol.json',metrics:keys,plot:'All heldout nonterminal states; same axes; diagonal y=x; no explanatory body text'},null,2);
}
await(await PresentationFile.exportPptx(p)).save(build+'/candidate.pptx');
for(let i=p.slides.items.length-3;i<p.slides.items.length;i++)await fs.writeFile(build+`/render/slide-${i+1}.png`,new Uint8Array(await(await p.export({slide:p.slides.items[i],format:'png',scale:1})).arrayBuffer()));
await fs.writeFile(build+'/inspect.ndjson',(await p.inspect({kind:'slide,table,chart,textbox',maxChars:1500000})).ndjson);
console.log('APPENDED',p.slides.items.length);

