import {chromium} from '../infra/node_modules/playwright-core/index.mjs'
import {fourTierMapFixture as fixture} from '../pin/FE/src/test/fixtures/fourTierMapFixture.js'
import assert from 'node:assert/strict'
const b=await chromium.launch({executablePath:await (await import('../infra/node_modules/@sparticuz/chromium/build/index.js')).default.executablePath()})
try{
const p=await b.newPage({viewport:{width:1400,height:900}})
p.setDefaultTimeout(4000)
p.on('pageerror',()=>console.error('Browser page error'))
let sent
await p.route('**/*',r=>{
const path=new URL(r.request().url()).pathname
if(new URL(r.request().url()).hostname!=="localhost")return r.abort()
if(r.request().resourceType()==="document")return r.fulfill({path:"infra/delta-dist/index.html"})
if(path.startsWith("/assets/")&&!path.includes(".."))return r.fulfill({path:"infra/delta-dist"+path})
const chunk_ids=["c70"]
if(path==="/auth/me")return r.fulfill({json:{user:{id:"synthetic",display_name:"Fixture"}}})
if(path==="/api/quizzes/results/a")return r.fulfill({json:{attempt_id:"a",quiz_id:"q",document_id:"doc",status:"graded",score:0,max_score:1,percentage:0,total_questions:1,correct_count:0,incorrect_count:1,questions:[{question_id:"one",question_text:"Đạo hàm x²?",verdict:"incorrect",question_type:"short_answer",user_answer:"0",correct_answer:"2x",chunk_ids}]}})
if(path==="/api/review-plans/a")return r.fulfill({json:{review_plan_id:"plan",attempt_id:"a",document_id:"doc",items:[{review_item_id:"item",topic:"Đạo hàm",priority:1,status:"critical_gap",mastery_score:0,reason:"Ôn lại",review_tasks:[],chunk_ids}]}})
if(path.includes("chunks"))return r.fulfill({json:{chunks:[2,70].map(i=>({chunk_id:"c"+i,chunk_index:i,section_id:"t",text:"dải màu tím"})),total:2}})
if(path.endsWith('/generate'))sent=r.request().postDataJSON()
return r.fulfill({json:path.endsWith("documents")?{documents:[{document_id:"doc",title:fixture.title,status:"completed",chunk_count:3}]}:path.endsWith("study-maps")?{study_maps:[{map_id:"m",status:"completed"}]}:path.endsWith("/m")?{map_id:"m",nodes:fixture.studyNodes.map(n=>n.node_id==="section-process"?{...n,chunk_ids:["c70"],section_id:"t"}:n),title:fixture.title}:path.endsWith("sections")?{sections:[{section_id:"t",level:1,title:"Quản lý tiến trình"}]}:path.endsWith("chunks")?{chunks:[],total:0}:{document_id:"doc",title:fixture.title,source_stem:"fixture"}})
})
await p.addInitScript(()=>localStorage.setItem("memvid-token",crypto.randomUUID()))
async function open(path){
await p.goto("http://localhost/app/study/"+path)
console.log(await p.locator('meta[name="studymap-build"]').getAttribute("content"))
}
console.log(new Date().toISOString(),b.version())
for(const [path,label] of [["result/a","Nguồn: 1 đoạn trong tài liệu"],["review/a","1 đoạn cần đọc lại"]]){
await open(path)
const el=p.getByText(label,{exact:true}).first()
await el.click({timeout:15000})
await p.waitForTimeout(600)
const state=await el.evaluate(e=>[e.tagName,!!e.closest("a,button,[role=button]")])
console.log(label,state,"reader",await p.locator(".reader-chunk").count(),"new tabs",p.context().pages().length-1)

}
await open("map/doc")
const topic=p.getByRole("button",{name:"Quản lý tiến trình",exact:true});await topic.press("Enter");await p.locator("[data-selected=true][data-map-role]").waitFor({state:"attached"});console.log("selected",await topic.getAttribute("aria-pressed"))
await p.waitForTimeout(500)


const links=p.locator('a[href*="/study/quiz/new"]');console.log("map navigation",await links.evaluateAll(xs=>xs.map(e=>e.getAttribute("href"))));await links.filter({visible:true}).first().click();await p.waitForTimeout(600);
const picker=await p.locator(".qz-doc").count();if(picker){await p.locator(".qz-doc").click();console.log("manual document reselection")}await p.getByText("Toàn bộ tài liệu",{exact:true}).first().waitFor();console.log("scope reset to entire document");
await p.getByRole("button",{name:"Quản lý tiến trình"}).click()
await p.getByRole("button",{name:"Tạo quiz",exact:true}).click()
await p.waitForTimeout(400)

assert.equal(sent.document_id,"doc")
assert.deepEqual(sent.scope.section_ids,["t"])
console.log("document picker",picker)}finally{await b.close()}
