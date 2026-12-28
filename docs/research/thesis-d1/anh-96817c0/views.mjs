import {build} from '../pin/FE/node_modules/esbuild/lib/main.js'
import {chromium} from '../infra/node_modules/playwright-core/index.mjs'
import assert from 'node:assert/strict'
const result=await build({stdin:{contents:`import React from "react"; import {createRoot} from "react-dom/client"; import Reader from "./src/components/Layout/ReaderPane.jsx";
const r=createRoot(document.querySelector("main"));window.show=id=>r.render(<Reader active selectedSources={["alpha"]} citation={{stem:"alpha",kind:"studymap",id,text:"dải màu tím",nonce:id}}/>);show("c70")`,loader:'jsx',resolveDir:process.cwd()+'/pin/FE'},bundle:true,write:false,jsx:'automatic',define:{'import.meta.env':'{}','process.env.NODE_ENV':'"production"'}})
const b=await chromium.launch({executablePath:await (await import('../infra/node_modules/@sparticuz/chromium/build/index.js')).default.executablePath()})
try{
const p=await b.newPage({viewport:{width:800,height:520}})
p.on('pageerror',()=>console.error('Browser page error'))
await p.route('**/*',r=>{
const u=new URL(r.request().url())
if(u.hostname!=='localhost')return r.abort()
if(u.pathname==='/')return r.fulfill({contentType:'text/html',body:'<meta charset=utf-8><style>main{max-width:620px;margin:auto;font:18px sans-serif}.reader-chunk{padding:10px}.reader-chunk--highlighted{background:gold}</style><main></main>'})
return r.fulfill({json:u.pathname.endsWith('sections')?{sections:[{section_id:'s',title:'Alpha'}]}:u.pathname.endsWith('chunks')?{total:90,chunks:Array.from({length:90},(_,i)=>({section_id:'s',chunk_id:'c'+i,chunk_index:i,text:'Đoạn '+i+' '+([2,70].includes(i)?'dải màu tím':'Đa thức')}))}:{documents:[{document_id:'doc',source_stem:'alpha',title:'Alpha',status:'completed'}]}})
})
await p.goto('http://localhost/')
await p.addScriptTag({content:result.outputFiles[0].text})
const h=p.locator('.reader-chunk--highlighted')
await h.waitFor({timeout:5000})
await p.waitForFunction(()=>scrollY>0,null,{timeout:2500})
assert.match(await h.innerText(),/70/)
console.log(b.version(),await h.innerText(),await h.boundingBox())
assert.ok((await h.boundingBox()).y<500)

await p.evaluate(()=>show("invalid"))
await h.waitFor({state:'detached',timeout:2000})
console.log("invalid no highlight")
}finally{await b.close()}
