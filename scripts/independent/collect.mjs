// Runs with Node 22.13+ and Python 3.11+ on Linux. No packages or app credentials.
import {execFileSync} from 'node:child_process'
import {existsSync, mkdirSync, readFileSync, renameSync, writeFileSync} from 'node:fs'
import {resolve,join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {acceptable,summary,weekBefore} from '../../lib/market-schema.mjs'

function collect(kind,pending=null){
 const script=new URL(kind==='jobs'?'../federal34.py':'./oes_api.py',import.meta.url)
 // No runner secrets, repository credentials or visitor inputs reach a collector.
 const data=execFileSync('python3',['-I',fileURLToPath(script)],{
  env:Object.fromEntries(['PATH','SSL_CERT_FILE','HTTPS_PROXY','https_proxy','NO_PROXY','no_proxy'].filter(k=>process.env[k]).map(k=>[k,process.env[k]])),
  input:JSON.stringify(pending),timeout:210000,maxBuffer:1250000,stdio:['pipe','pipe','pipe']
 })
 return JSON.parse(data)
}
const read=path=>existsSync(path)?JSON.parse(readFileSync(path,'utf8')):null
function write(path,data){
 const bytes=JSON.stringify(data)
 if(Buffer.byteLength(bytes)>2600000)throw Error('Oversized snapshot')
 writeFileSync(path+'.tmp',bytes)
 if(JSON.stringify(read(path+'.tmp'))!==bytes)throw Error('Write mismatch')
 renameSync(path+'.tmp',path)
}
// The initial edition comes from the official workbook collector. Check its
// national rows and each newly acquired state before using it to bridge day one.
function verifyInitial(seed,pending){
 if(!pending||pending.year!==seed.year||
    Object.keys(pending.national).length!==15||Object.keys(pending.states).length!==4)throw Error('Initial wages required')
 for(const [spec,us] of Object.entries(pending.national)){
  const row=seed.records[spec]
  if(row.soc!==us.soc||row.mean!==us.mean||JSON.stringify(row.US)!==JSON.stringify(us.US))throw Error('National mismatch')
  for(const [state,values] of Object.entries(pending.states)){
   const expected=row.bounds.includes(state)?'#':row.states[state]??null
   if(JSON.stringify(expected)!==JSON.stringify(values[spec]))throw Error('State mismatch')
  }
 }
 return seed
}
function sweep(dir,today,old,request){
 const file=join(dir,'oe-progress.json')
 const checkpoint=read(file)
 const seed=old?null:read(join(dir,'initial-wages.json'))
 if(!old&&(!acceptable(seed,'wages',today)||Date.parse(today)-Date.parse(seed.checked)>=28*86400000))
  throw Error('Initial wages required')
 if(checkpoint?.attempt>=today){
  if(checkpoint.attempt!==today||checkpoint.failed)throw Error('Previous attempt failed')
  return old??verifyInitial(seed,checkpoint.pending)
 }
 // Typical full check every 28 days, with 13 collection days starting on day 16.
 if(old&&!checkpoint?.pending&&Date.parse(today)-Date.parse(old.checked)<16*86400000)return old
 const pending=old?(checkpoint?.pending??null):null
 write(file,{attempt:today,failed:true,pending})
 const result=request('wages',pending)
 if(result.restart){
  write(file,{attempt:today,failed:true,pending:null})
  throw Error('Release changed')
 }
 const next=result.wages??old??verifyInitial(seed,result.pending)
 if(result.wages&&(!acceptable(next,'wages',today,old)||next.checked!==today)){
  write(file,{attempt:today,failed:true,pending:null})
  throw Error('Invalid completed release')
 }
 if(!result.wages&&!result.pending)throw Error('Missing result')
 write(file,{attempt:today,failed:false,pending:result.pending})
 return next
}
export function update(dir,today,fetchSource,request=collect){
 mkdirSync(dir,{recursive:true})
 const file=join(dir,'latest.json')
 const before=read(file)
 const result={jobs:null,wages:null,prior:null}
 const failed=[]
 for(const kind of ['jobs','wages']){
  const old=before?.[kind]??null
  if(old&&!acceptable(old,kind,today))throw Error('Invalid existing '+kind)
  result[kind]=old
  if(kind==='wages'&&!fetchSource){
   try{result.wages=sweep(dir,today,old,request)}catch(e){
    const detail=e.stderr?.toString().trim()||e.message
    if(/^(OEWS public API update failed: [A-Za-z ]{1,40}|Initial wages required|National mismatch|State mismatch|Previous attempt failed|Release changed|Invalid completed release)$/.test(detail))
     console.error(detail)
    failed.push(kind)
   }
   continue
  }
  const interval=kind==='jobs'?1:28
  if(old&&Date.parse(today)-Date.parse(old.checked)<interval*86400000)continue
  try{
   const next=(fetchSource??request)(kind)
   if(!acceptable(next,kind,today,old)||next.checked!==today||Buffer.byteLength(JSON.stringify(next))>1250000)
    throw Error('Bad edition')
   result[kind]=next
  }catch{
   // One failed provider must not stall a healthy provider or change its date.
   failed.push(kind)
  }
 }
 if(!result.jobs||!result.wages)throw Error('Could not initialize '+failed.join(', '))
 const date=result.jobs.checked
 const slot=join(dir,'jobs-'+new Date(date).getUTCDay()+'.json')
 const prior=date===before?.jobs.checked?before.prior:read(slot)
 if(prior&&prior.checked===weekBefore(date)&&acceptable(prior,'jobs',today))result.prior=prior
 if(before?.jobs.checked!==date)write(slot,result.jobs)
 if(JSON.stringify(result)!==JSON.stringify(before))write(file,result)
 const progress=read(join(dir,'oe-progress.json'))
 return {failed,statesChecked:progress?.pending?Object.keys(progress.pending.states).length:null,jobs:summary(result.jobs),wages:summary(result.wages),comparison:result.prior?.checked??null}
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 try{
  const report=update('editions',new Date().toISOString().slice(0,10))
  console.log(JSON.stringify(report))
  if(report.failed.length)process.exitCode=2
 }catch(e){
  // Commit the attempt marker even when a first publication was impossible.
  if(!e.message.startsWith('Could not initialize ')||!existsSync('editions/oe-progress.json'))throw e
  console.error(e.message)
  process.exitCode=2
 }
}
