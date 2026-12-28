import {build} from '../pin/FE/node_modules/esbuild/lib/main.js'
import {chromium} from '../infra/node_modules/playwright-core/index.mjs'
import fs from "node:fs"
import assert from 'node:assert/strict'
const result=await build({stdin:{contents:`import React from "react"; import {createRoot} from "react-dom/client";
import {ReviewedQuestion} from "./src/pages/study/QuizResult.jsx";
import {ReviewItem} from "./src/pages/study/ReviewGuide.jsx";
import SummaryPane from "./src/components/Layout/SummaryPane.jsx";
import {StudyContext} from "./src/study/studyContext";
const r=createRoot(document.querySelector("main"));
const study={selectDocument(){},selectSummary(){},selectEntity(){},selectedSummary:null}
window.summary=data=>r.render(<StudyContext.Provider value={study}><SummaryPane data={data} loadDocuments={async()=>[]}/></StudyContext.Provider>)
const chunk_ids=["c70"]
r.render(<><ReviewedQuestion order={1} question={{question_text:"Đạo hàm x²?",verdict:"incorrect",question_type:"short_answer",user_answer:"0",correct_answer:"2x",chunk_ids}}/><ReviewItem item={{topic:"Đạo hàm",priority:1,status:"critical_gap",mastery_score:0,reason:"Ôn lại",review_tasks:[],chunk_ids}}/></>)`,loader:'jsx',resolveDir:process.cwd()+'/pin/FE'},bundle:true,write:false,jsx:'automatic',loader:{'.css':'empty'},define:{'import.meta.env':'{}','process.env.NODE_ENV':'"production"'},plugins:[{name:"expose",setup(b){b.onLoad({filter:/(QuizResult|ReviewGuide)\.jsx$/},a=>({loader:"jsx",contents:fs.readFileSync(a.path,"utf8")+"\nexport {"+(a.path.endsWith("QuizResult.jsx")?"ReviewedQuestion":"ReviewItem")+"}"}))}}]})
const b=await chromium.launch({executablePath:await (await import('../infra/node_modules/@sparticuz/chromium/build/index.js')).default.executablePath()})
try{
const p=await b.newPage({viewport:{width:800,height:640}})
p.setDefaultTimeout(3500)
p.on('pageerror',()=>console.error('Browser page error'))
await p.route('**/*',r=>r.request().resourceType()==="document"?r.fulfill({contentType:"text/html",body:"<meta charset=utf-8><style>main{max-width:620px;margin:auto;font:17px sans-serif}article,li{padding:10px}</style><main></main>"}):r.abort())
await p.goto('http://localhost/')
await p.addScriptTag({content:result.outputFiles[0].text})
await p.evaluate(data=>window.summary(data),JSON.parse(fs.readFileSync('infra/partial.json')))
await p.getByText(/Một số phần chưa tóm tắt được.*section:B/).first().waitFor()
await p.getByText(/Kết quả mục A/).first().waitFor()
console.log("D05 degraded warning + section A visible")

await p.reload()
await p.addScriptTag({content:result.outputFiles[0].text})
let opened=[]
for(const label of ["Nguồn: 1 đoạn trong tài liệu","1 đoạn cần đọc lại"]){
const el=p.getByText(label,{exact:true})
await el.click()
await p.waitForTimeout(350)
console.log(label,await el.evaluate(e=>e.tagName))
opened.push(await p.locator('.reader-chunk--highlighted').count())
}

assert.deepEqual(opened,[1,1])
}finally{await b.close()}
