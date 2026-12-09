import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {pathToFileURL} from 'node:url';
const workspace='C:/Users/tatsu/Master-Research/out/RPG_20261124_slides';
const build=workspace+'/build';
const runtime='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1116-1220-0_26.1116.1220.0_x64__3k8sg7r9htsxt/dependencies';
process.env.RUNTIME_NODE_MODULES=runtime+'/node/node_modules';
const skill='C:/Users/tatsu/.codex/plugins/cache/openai-primary-runtime/presentations/26.1116.12020/skills/presentations';
const source='C:/Users/tatsu/Downloads/進捗報告_1125.pptx';
const {PresentationFile,FileBlob}=await import(pathToFileURL(runtime+'/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').href);
const {finalizePresentation,applyPresentationChartFont}=await import(pathToFileURL(skill+'/container_tools/artifact_tool_utils.mjs').href);
const raw=JSON.parse(await fs.readFile('C:/Users/tatsu/Master-Research/out/RPG_20261124/results.json','utf8'));
const data=raw.conditions.filter(r=>['rule','random'].includes(r.policy));
await fs.mkdir(workspace+'/data',{recursive:true});
await fs.writeFile(workspace+'/data/results_24conditions.json',JSON.stringify({conditions:data,
 summary:{conditions:24,battles:9600,states:data.reduce((a,r)=>a+r.states,0),continuations:data.reduce((a,r)=>a+r.continuations,0),constant_conditions:data.filter(r=>r.saturated).length},
 policy_labels:{rule:'ルール',random:'random'}},null,2));
const p=await PresentationFile.importPptx(await FileBlob.load(source));
const originals=[...p.slides.items];
const originalRecords=(await p.inspect({kind:'slide',maxChars:100000})).ndjson.trim().split('\n').map(JSON.parse).filter(r=>r.kind==='slide');
const originalIds=originalRecords.map(r=>r.id);
const palette={hp:'#477BB5',ltd2:'#D59B32',time:'#328866',hp_joint:'#9A63B0',resource_time:'#CA6355'};
const labels={hp:'HP比率差',ltd2:'LTD2',time:'撃破時間差',hp_joint:'HP差＋残量',resource_time:'MP・回復込み'};
const keys=Object.keys(labels);
const nativeTags=['simple_p3_e1_rule','intermediate_p3_e1_rule','complex_p4_e1_rule'];
const native=nativeTags.map(tag=>data.find(r=>r.tag===tag));
const envLabels=['①通常攻撃','②MP・回復','③補助・蘇生'];
const added=[], tableSlides=[],chartSlides=[];
function text(slide,value,left,top,width,height,size=26,bold=false,color='#000000'){
 const shape=slide.shapes.add({geometry:'textbox',name:'text-'+slide.shapes.items.length,
 position:{left,top,width,height},fill:'none',line:{fill:'none',width:0}});
 shape.text=value;
 shape.text.style={typeface:'Meiryo',fontSize:size,color,bold,alignment:'left'};
 return shape;
}
function page(title,section='実験',note=''){
 const slide=p.slides.add({width:1280,height:720,background:{fill:'#FFFFFF'}});
 text(slide,section,30,23,1050,38,24);
 slide.shapes.add({geometry:'line',position:{left:30,top:66.5,width:1220,height:0},line:{fill:'#606060',width:1}});
 text(slide,title,30,86,1220,64,42.67,true);
 if(note)text(slide,note,65,655,1150,48,18,false,'#444444');
 added.push(slide);
 return slide;
}
function lines(slide,items,top=180,gap=92,size=27){
 items.forEach((s,i)=>text(slide,s,85,top+i*gap,1110,gap-12,size));
}
function table(slide,values,top=185,height=370,widths=null,size=23){
 const columns=values[0].length;
 const t=slide.tables.add({rows:values.length,columns,left:65,top,width:1150,height,
 values:values.map(row=>row.map(String)),...(widths?{columnWidths:widths}:{})});
 t.borders.assign({fill:'#777777',width:.8,style:'solid'});
 for(let r=0;r<values.length;r++)for(let c=0;c<columns;c++){
  const cell=t.getCell(r,c);cell.text.style={typeface:'Meiryo',fontSize:size,color:'#000000',bold:r===0};
  cell.fill=r===0?'#E7E7E7':'#FFFFFF';
 }
 tableSlides.push(slide);
 return t;
}
function chart(slide,categories,series,{top=190,height=365,max=.25,format='0.000',percent=false}={}){
 const c=slide.charts.add('bar',{position:{left:75,top,width:1125,height},categories,
 series:series.map(s=>({name:s.name,values:s.values.map(v=>Number(v.toFixed(8))),fill:s.color})),
 hasLegend:true,legend:{position:'top',overlay:false,textStyle:{typeface:'Meiryo',fontSize:21}},
 barOptions:{direction:'column',grouping:'clustered',gapWidth:100,overlap:0},
 xAxis:{textStyle:{typeface:'Meiryo',fontSize:22},line:{fill:'#666666',width:1}},
 yAxis:{min:0,max,numberFormatCode:percent?'0%':format,textStyle:{typeface:'Meiryo',fontSize:19},
  majorGridlines:{fill:'#DDDDDD',width:.7},title:{text:percent?'継続実験の勝率':'Brier誤差（小さいほど良い）',textStyle:{typeface:'Meiryo',fontSize:20}}},
 dataLabels:{showValue:true,position:'outEnd',numberFormatCode:percent?'0.0%':format,textStyle:{typeface:'Meiryo',fontSize:18}},
 chartFill:'#FFFFFF',plotAreaFill:'#FFFFFF'});
 applyPresentationChartFont(c,{fontFamily:'Meiryo'});
 chartSlides.push(slide);return c;
}
const sourceNote='出典：RPG_20261124/results.json。元戦闘単位280学習・120評価。各状態64継続。';
function notes(slide,body){slide.speakerNotes.text=body+'\n'+sourceNote;}
const fmt=v=>v.toFixed(4);

let s=page('今回の実験の目的と追加条件','実験','24条件で159,292途中状態・10,194,688継続。初期状態24件は主評価と分離');
lines(s,['目的：戦闘展開を制御するための、戦況指標の妥当性を比較',
 'HP比率差・LTD2・撃破時間差を維持し、HP残量とMP・回復の情報を追加',
 '3環境 × 味方3／4人 × 敵1／3体 × ルール／randomの2方策',
 '24条件・9,600元戦闘。敵複数と異なるプレイヤー行動でも評価'],180,104,27);
notes(s,'今回の発表はルール方策とrandom方策のみを集計。既存の生データを再集計し、新規戦闘や条件の再調整は行っていない。');

s=page('3つのRPG環境','実験設定','各環境で味方3人・4人、敵1体・3体の両条件を実行');
table(s,[['項目','①通常攻撃','②MP・回復','③補助・蘇生'],
 ['MP・攻撃魔法','なし','あり','あり'],['回復','なし','あり','あり'],
 ['蘇生・補助','なし','なし','あり'],['行動順','同時攻撃','固定順','素早さ順'],
 ['敵行動','単体攻撃','単体攻撃','全体攻撃・構え等'],
 ['敵全体HP／攻撃力','800／80','3,600／80','2,200／85']],180,410,[260,290,290,310]);
notes(s,'①はターン開始時に生存した全員の攻撃を同時適用。②は戦士、魔法使い、僧侶、補助役、敵の順で、各行動後に勝敗判定。③は元の防御力、命中率、強化、軽減、蘇生、構えを維持。環境間は複数のルール・能力値が異なり、単一要因の因果比較ではない。');

s=page('キャラクターの能力値','実験設定','表記：HP／MP／通常攻撃力。4人目は補助役。①②では補助技能を使わない');
table(s,[['役割','①通常攻撃','②MP・回復','③補助・蘇生'],
 ['戦士','300／0／20','300／0／65','300／0／65'],['魔法使い','140／0／70','190／100／24','190／100／24'],
 ['僧侶','220／0／40','220／120／22','220／120／22'],['補助役（4人時）','240／0／30','240／90／30','240／90／30']],180,315,[260,290,290,310]);
text(s,'②の攻撃魔法：110ダメージ・MP10　　回復：95・MP8',90,540,1100,45,27);
text(s,'①②の攻撃命中率90%。回復は必中で最大HPまで',90,595,1100,40,25);
notes(s,'中間環境の補助役のMP90は未使用。全員HP・MP最大で開始。複雑環境では攻撃命中率92%、魔法95%、敵90%、大技必中。魔法や回復量は固定だが防御力・軽減・強化等も適用。');

s=page('勇者AIと敵3体の設定','実験設定','最適性を保証するAIではなく、学習済みの強化学習方策も使用していない');
table(s,[['条件','設定'],['ルール方策','低HPの敵を優先。MPがあれば魔法。②では味方HP55%未満で回復'],
 ['random方策','合法な「行動と対象の組」から一様に選択'],
 ['敵3体','元ボスの総HP・基礎攻撃力を3体に整数配分']],185,260,[260,890],24);
text(s,'①の例：敵HP267・267・266、攻撃力27・27・26',85,495,1120,45,26);
text(s,'総量が同じでも、撃破による手数減少で実効難度は変わる',85,555,1120,55,27,true);
notes(s,'③のルール方策は旧設定の12%ランダム代替行動も維持。randomは技能単位ではなく合法な技能・対象の組を一様選択。敵は①②では生存味方から一様に攻撃対象を選択。③では旧技能重みで敵ごとに選択。敵の防御力・素早さは各体に残すため、敵数だけの純粋な因果比較ではない。');

s=page('従来の3指標','比較指標','D：現在使える攻撃の最大期待ダメージ／ターン。HPの分母は開始時最大HP合計で固定');
text(s,'HP比率差',80,175,1120,45,29,true,palette.hp);
text(s,'味方HP残存率 − 敵HP残存率',110,228,1080,45,28);
text(s,'LTD2',80,310,1120,45,29,true,palette.ltd2);
text(s,'味方の Σ(√現在HP × D) − 敵の Σ(√現在HP × D)',110,363,1080,45,27);
text(s,'撃破時間差',80,445,1120,45,29,true,palette.time);
text(s,'(T全滅 − T勝利) ÷ (T全滅 ＋ T勝利)',110,498,1080,45,27);
text(s,'T勝利＝敵HP合計／味方火力　 T全滅＝味方HP合計／敵火力',110,558,1080,45,24);
notes(s,'Dは現在使える攻撃の最大期待ダメージ。命中率、防御力、現在の補助効果等を反映。従来指標は将来のMP枯渇や回復・蘇生を明示的に評価しない。正負が勝率50%を示す保証はない。');

s=page('追加①：HP比率差とHP残量水準','追加指標','残量だけを有利度とは扱わず、HP比率差と組み合わせた2入力で評価');
text(s,'同じHP比率差でも、双方のHP残量は異なる',80,175,1120,50,29,true);
table(s,[['状態','HP比率差','HP残量水準'],['味方100%・敵100%','0','1.0'],['味方10%・敵10%','0','0.1'],['味方80%・敵20%','＋0.6','0.5']],255,240,[640,245,265],26);
text(s,'HP残量水準 ＝（味方HP残存率 ＋ 敵HP残存率）÷ 2',85,550,1115,50,28);
notes(s,'HP残存率＝現在HP合計／開始時最大HP合計。HP差＋残量は、2つの入力を標準化したロジスティック回帰。他の単一指標より傾きパラメータが1つ多い。HP残量の追加が予測を改善するかを別途評価し、残量の大小だけで有利・不利を決めない。');

s=page('追加②：MP・回復込みの撃破時間差','追加指標','将来の蘇生・補助・個別敵の撃破順を明示的に予測するモデルではない');
table(s,[['考慮する要素','計算に反映した内容'],['魔法使いの残MP','魔法の使用可能回数を制限。MP切れ後は通常攻撃'],
 ['僧侶の回復能力','生存、残MP、回復余地、推定生存期間から回復回数を近似'],
 ['回復の手番消費','回復する回数分、僧侶の攻撃機会を差し引く']],185,300,[320,830],24);
text(s,'資源を考慮したT勝利・T全滅を推定し、従来と同じ形で正規化',85,535,1115,80,28);
notes(s,'魔法回数は残MP÷消費MPの整数部と推定期間で制限。僧侶の回復回数は残MP、推定勝利時間、現在HP÷推定被ダメージによる生存期間、全体の回復余地で制限。回復手番の攻撃を控除し、30回の減衰付き反復で時間を近似。対象単位の過剰回復や、実際の方策の行動選択を完全には再現しない。');

s=page('継続実験と評価方法','検証方法','初期・決着状態を主評価から除外。同一戦闘由来の状態は学習と評価にまたがらない');
table(s,[['手順','設定'],['状態収集','各条件400戦闘。決着前の全ターン終了時を保存'],['勝ちやすさの推定','各状態から乱数を変更して64回継続'],
 ['勝率への変換','280戦闘で標準化とロジスティック回帰を学習'],['未使用データで評価','残り120戦闘でBrier誤差と状態の見分け率を評価']],175,325,[330,820],24);
text(s,'Brier誤差：予測勝率と勝敗（勝利1・非勝利0）の二乗誤差',80,535,1120,50,27,true);
text(s,'値が小さいほど良い。区間は元戦闘単位1,000回再抽出',80,593,1120,42,25);
notes(s,'主集計は状態等重み。元戦闘等重みでの学習・評価も感度分析。Brierは継続ごとの二値勝敗から独立再計算した。相打ちは非勝利として扱い別記録。100ターン上限による打ち切り0。95%区間は変換式固定で、学習の不確実性全体を含まない。');

s=page('以前と対応する条件での予測誤差','結果','敵1体・ルール方策。①②は味方3人、③は味方4人。同じ行の中で比較する');
const t=table(s,[['環境','HP比率差','LTD2','時間差','HP差＋残量','MP・回復込み'],...native.map((r,i)=>[envLabels[i],...keys.map(k=>fmt(r.metrics[k].mean))])],190,255,[275,170,145,170,195,195],24);
[[1,3],[1,5],[2,5],[3,3]].forEach(([r,c])=>{t.getCell(r,c).fill='#E1EFE9';t.getCell(r,c).text.style={typeface:'Meiryo',fontSize:24,bold:true,color:'#000000'};});
text(s,'①は従来の時間差と同じ。②はMP・回復込みが最良',80,490,1120,50,28,true);
text(s,'③はHP残量の追加で改善。ただし全候補では従来の時間差が最良',80,553,1120,75,27);
notes(s,'HP差＋残量だけ2入力。表の緑は各環境の最小Brier。旧実験の数値との差は継続乱数等も違うため指標変更の効果と解釈しない。今回の同じ継続データで5候補を比較。');

s=page('HP残量の追加による変化','結果','HP差＋残量は2入力。比較するモデルの自由度が1つ多い');
chart(s,envLabels,[{name:labels.hp,values:native.map(r=>r.metrics.hp.mean),color:palette.hp},
 {name:labels.hp_joint,values:native.map(r=>r.metrics.hp_joint.mean),color:palette.hp_joint}],{max:.22});
text(s,'③の誤差改善量：0.0083　95%区間［0.0050, 0.0120］',85,575,1115,45,27,true);
text(s,'①②では今回の95%区間から明確な改善を確認できない',85,615,1115,36,23);
notes(s,'改善量＝HP比率差のBrier−HP差＋残量のBrier。①0.003467、95%区間[-0.001089,0.007905]。②-0.000318、[-0.001183,0.000492]。③0.008324、[0.005017,0.012026]。棒には点推定を表示し、区間は本文に明記。');

s=page('MP・回復の考慮は中間環境で改善','結果','①はMPなしのため同じ結果。複雑環境では将来の蘇生・補助等を十分に扱えない');
chart(s,envLabels,[{name:labels.time,values:native.map(r=>r.metrics.time.mean),color:palette.time},
 {name:labels.resource_time,values:native.map(r=>r.metrics.resource_time.mean),color:palette.resource_time}],{max:.19});
text(s,'②の改善量：0.0071　95%区間［0.0045, 0.0103］',85,575,1115,45,27,true);
text(s,'③は0.1153に対して0.1185。今回の近似では悪化',85,615,1115,36,24);
notes(s,'改善量＝従来時間差のBrier−MP・回復込みBrier。②0.007066[0.004509,0.010304]。③-0.003159[-0.004654,-0.001540]。③で悪化した原因を蘇生・補助だけに帰属できない。MP・回復の計算近似、実際の方策との違い等も原因候補。');

s=page('方策と敵人数による元戦闘勝率','結果（各セル400元戦闘）');
const winrows=[];
for(const [ei,kind] of ['simple','intermediate','complex'].entries())for(const party of [3,4])for(const enemies of [1,3]){
 const rs=['rule','random'].map(policy=>data.find(r=>r.kind===kind&&r.party===party&&r.enemies===enemies&&r.policy===policy));
 winrows.push([`${['①通常攻撃','②MP・回復','③補助・蘇生'][ei]}　${party}対${enemies}`,...rs.map(r=>(r.source_wins/4).toFixed(2)+'%')]);
}
table(s,[['環境・味方対敵','ルール方策','random方策'],...winrows],165,467,[650,250,250],20);
notes(s,'元戦闘勝率＝400戦闘のうち勇者が勝った割合。単純環境の敵1体では全員通常攻撃なのでrandomの技能選択の意味が小さく、乱数消費の違いもある。敵3体のルール方策は全勝に偏る。性能評価の情報量が不足する条件を区別する。');

s=page('敵3体・random方策での予測誤差','結果','敵3体のルール方策は全勝に近いため、勝敗が分かれたrandomの例を比較');
const multi=data.filter(r=>r.enemies===3&&r.policy==='random'&&!(r.kind==='simple'&&r.party===4));
table(s,[['環境・味方人数','HP比率差','時間差','HP差＋残量','MP・回復込み'],...multi.map(r=>[
 `${envLabels[['simple','intermediate','complex'].indexOf(r.kind)]}・${r.party}人`,...['hp','time','hp_joint','resource_time'].map(k=>fmt(r.metrics[k].mean))])],185,320,[365,180,180,215,210],23);
text(s,'②③の敵複数条件では、MP・回復込み指標は従来の時間差を上回らず',80,545,1120,80,27,true);
notes(s,'単純4人対3体randomは評価側の推定勝率が一定なので表から除いた。②3人対3体は元戦闘1勝/400で低勝率に偏り、数値の解釈に注意。敵3体の総HP・基礎攻撃を配分しても撃破による手数減少や防御減算の影響が変わり、難度は一致しない。');

s=page('同じHPでもMPによって勝ちやすさが変わる','補助実験','主評価と分離した人工状態。各状態64回。自然に到達できる状態とは限らない');
chart(s,['双方HP100%・MP満タン','双方HP10%・MP満タン','双方HP10%・MPゼロ'],[
 {name:'②MP・回復（3人対1体）',values:[.25,.984375,.015625],color:palette.resource_time},
 {name:'③補助・蘇生（4人対1体）',values:[.765625,.890625,.21875],color:palette.time}],{max:1.15,percent:true});
text(s,'すべてHP比率差は0。HP残量水準は順に1.0、0.1、0.1',85,580,1115,50,27,true);
notes(s,'出典：RPG_20261124/diagnostic_probes.csv。今回の2方策24条件では人工状態72件、4,608継続。図はルール方策の代表条件。HP10%は陣営ごとの合計が厳密に10%になるよう整数配分。学習・評価・指標定義選択には用いない。各64回の推定に誤差があり、割合だけで母集団へ一般化しない。');

s=page('結果の解釈と実験の限界','考察','ルール・randomの24条件のみを集計。勝率が一定の条件の低誤差を識別性能と解釈しない');
lines(s,['24条件中5条件で、評価側の推定勝率が完全に一定',
 '一定でない条件にも、全勝・全敗に近い条件が残る',
 'HP残量の追加は2入力化。追加情報と自由度増加を区別する必要',
 'MP・回復は近似。実際の方策、将来の蘇生、敵の撃破順を十分に扱えない',
 '今回の結果は探索的。別シード・人間プレイヤーへの一般化は未検証'],175,86,26);
notes(s,'5条件は単純4人対3体のルールとrandom、中間3人対3体rule、中間4人対3体rule、複雑4人対3体rule。元戦闘全勝でも、保存状態からの継続結果に稀な敗北がある場合は評価勝率が完全一定ではない。今回の検証はモデル固定のブートストラップで学習不確実性の全体を含まない。');

s=page('今回の到達点と次の検証','考察');
lines(s,['HP残量により、同じHP比率差の異なる消耗状態を区別できる',
 'MP・回復の考慮は中間環境で改善。複雑・敵複数では近似の改良が必要',
 '次の優先課題：勝敗が偏った条件を調整し、比較できる状態を確保',
 'その後、蘇生・敵撃破による火力変化を含め、独立シードで再評価'],185,105,28);
notes(s,'人間の緊張感や介入の自然さを検証した実験ではない。戦況指標の勝ちやすさとの関係を比較した段階。次のバランス調整は提案であり、今回の集計時に設定を変更したわけではない。');

const mainSlides=[...added];
const appendix=[];
for(const [i,kind] of ['simple','intermediate','complex'].entries()){
 s=page(`${envLabels[i]}の全8条件の結果`,'付録','Brier誤差。勝率一定の条件は比較対象外。異なる行の誤差の大小で環境を順位づけしない');
 const rs=data.filter(r=>r.kind===kind);
 const vals=[['味方対敵・方策','元勝率','HP差','LTD2','時間差','HP差＋残量','MP・回復'],...rs.map(r=>[
 `${r.party}対${r.enemies} ${r.policy==='rule'?'ルール':'random'}`,(r.source_wins/4).toFixed(2)+'%',
 ...keys.map(k=>r.saturated?'比較対象外':fmt(r.metrics[k].mean))])];
 table(s,vals,180,390,[265,125,135,135,150,170,170],20);
 text(s,'評価側の状態数・95%区間・見分け率は保存データに記録',80,600,1120,40,24);
 notes(s,`環境${kind}、ルールとrandomの全8条件。元勝率は400元戦闘の勝利割合。Brierは同じ行の入力候補間で比較。非一定でも勝率が0/1に近い場合の識別性能は慎重に解釈する。`);
 appendix.push(s);
}

// Keep the supplied background and planning slides, replacing its obsolete experiment section.
p.slides.keep([...originalIds.slice(0,8),...originalIds.slice(16),...added.map(x=>x.id)]);
p.slides.reorder([...originalIds.slice(0,8),...mainSlides.map(x=>x.id),...originalIds.slice(16),...appendix.map(x=>x.id)]);
// Update the original plan to reflect completed experiments, without altering its overall design.
const records=(await p.inspect({kind:'textbox,shape',maxChars:300000})).ndjson.trim().split('\n').map(JSON.parse);
for(const r of records){
 if(r.slideIndex===29&&r.text==='実装と戦闘ログに基づく指標の検証')p.resolve(r.id).text='指標の改良と戦闘展開の制御';
 if(r.slideIndex===29&&r.text==='Implementation and Initial Validation')p.resolve(r.id).text='Metric Refinement and Battle Progression Control';
 if(r.slideIndex===29&&r.text?.includes('ターン制')&&r.text?.includes('実装'))p.resolve(r.id).text='1. 勝敗が偏る条件のバランス調整';
 if(r.slideIndex===29&&r.text?.includes('大量の戦闘ログ'))p.resolve(r.id).text='2. 蘇生・敵撃破を含む指標の改良';
 if(r.slideIndex===29&&r.text?.includes('優勢度の算出'))p.resolve(r.id).text='3. 独立シードでの再評価';
 if(r.slideIndex===29&&r.text?.includes('Implement a turn-based'))p.resolve(r.id).text='1. Adjust conditions with strongly imbalanced outcomes.';
 if(r.slideIndex===29&&r.text?.includes('Gather a large number'))p.resolve(r.id).text='2. Include resurrection and enemy elimination in the metric.';
 if(r.slideIndex===29&&r.text?.includes('Calculate advantage and test'))p.resolve(r.id).text='3. Evaluate with independent random seeds.';
 if(r.slideIndex===27&&r.text==='優勢度の閾値設定')p.resolve(r.id).text='推定勝率に変換した尺度での閾値設定（案）';
 if(r.slideIndex===27&&r.text?.includes('3〜7ターン'))p.resolve(r.id).text='・3〜7ターン：追い込まれたときに推定勝率20%以下';
 if(r.slideIndex===27&&r.text?.includes('10ターン目'))p.resolve(r.id).text='・10ターン目：味方が復活した後に推定勝率50%以上';
}
// Refresh only the existing slide-number placeholders and manually authored page numbers.
for(const [i,slide] of p.slides.items.entries()){
 for(const shape of slide.shapes.items){
  if(/スライド番号/.test(shape.name||''))shape.text=String(i+1);
 }
 if(added.includes(slide))text(slide,String(i+1),1176,16,75,44,32);
}
const tableOwners=tableSlides.map(x=>p.slides.items.indexOf(x)+1);
const chartOwners=chartSlides.map(x=>p.slides.items.indexOf(x)+1);
const count=p.slides.items.length;
await fs.mkdir(build+'/render',{recursive:true});
for(const [i,slide] of p.slides.items.entries()){
 await fs.writeFile(build+`/render/slide-${String(i+1).padStart(2,'0')}.png`,new Uint8Array(await(await p.export({slide,format:'png',scale:.9})).arrayBuffer()));
}
await fs.writeFile(build+'/edited-inspect.ndjson',(await p.inspect({kind:'slide,textbox,shape,table,chart,notes',maxChars:900000})).ndjson);
const candidate=build+'/candidate.pptx';
await(await PresentationFile.exportPptx(p)).save(candidate);
console.log('EXPORTED',count,'slides',JSON.stringify({tableOwners,chartOwners}));
const result=await finalizePresentation({workspaceDir:workspace,candidatePath:candidate,
 finalPath:workspace+'/deliverables/進捗報告_1125_実験結果更新版_v3.pptx',
 pythonExecutable:runtime+'/python/python.exe',
 integrityValidatorPath:skill+'/container_tools/inspect_presentation_package_integrity.py',
 layoutValidatorPath:skill+'/container_tools/inspect_presentation_layout_geometry.py',
 layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--validate-heading-fit',
  ...tableOwners.flatMap(n=>['--require-native-table-slide',String(n)])],
 explicitTotalSlideCount:count,requiredNativeTableOwnerSlides:tableOwners,requiredNativeChartOwnerSlides:chartOwners,
 materializeLiteralChartWorkbooks:true,
 fontPolicy:{basis:'reference',families:['Meiryo','Arial','メイリオ','游ゴシック'],referencePath:source,referenceSha256:crypto.createHash('sha256').update(await fs.readFile(source)).digest('hex')},
 verifyArtifactToolImport:true,receiptPath:build+'/validation-v3.json'});
console.log('FINAL',JSON.stringify(result));
