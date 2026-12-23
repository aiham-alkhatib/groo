import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const source=fs.readFileSync(new URL('../desktop/eye.js',import.meta.url),'utf8');
const begin=source.indexOf('  async function snipKey()'),end=source.indexOf('  // The snip owns',begin);
const snip=source.slice(begin,end);
const run=new Function('busy','pending',`return (async()=>{
let snipping=false,snipped=null,chosenSource=pending?{}:null,count=0,sent=0;
const eyeState={state:busy?'capturing':'idle'},words={},lang='en',preparedOnce=true;
const bubble={isDestroyed:()=>false,isVisible:()=>true,show(){},webContents:{send(){sent++}}};
const placeBubble=()=>{},fromTaskbar=()=>{},pickRegion=async()=>{count++;return {display:'1',x:0,y:0,w:10,h:10}},desktopCapturer={getSources:async()=>[{display_id:'1'}]},screen={getAllDisplays:()=>[{id:'1',bounds:{width:100,height:100}}]};
${snip}
await snipKey();await snipKey();return {snipping,sent,count,chosen:!!chosenSource};})()`);
test('snip cannot replace a waiting look source',async()=>assert.deepEqual(await run(false,true),{snipping:false,sent:0,count:0,chosen:true}));
test('snip cannot enter the active look capture',async()=>assert.deepEqual(await run(true,false),{snipping:false,sent:0,count:0,chosen:false}));
test('snip retains ownership after its async key handler returns',async()=>assert.deepEqual(await run(false,false),{snipping:true,sent:1,count:1,chosen:true}));
