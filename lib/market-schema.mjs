import specialties from './specialties.json' with {type:'json'}

// Only the fixed, public federal fields below are accepted. No links, HTML,
// contacts, notes, user identifiers, workspaces or affiliate payloads.
const states='AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split(' ')
const socs='1223 1215 1216 1221 1217 1218 1214 1211 1212 1213 1222 1224 1241 1242 1243'.split(' ')
const codes=Object.fromEntries(socs.map((n,i)=>[specialties[i],'29-'+n]))
const keys=x=>x&&typeof x==='object'&&!Array.isArray(x)?Object.keys(x).sort().join(' '):''
const dt=d=>typeof d==='string'&&/^20\d\d-\d\d-\d\d$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d
const field=(s,n)=>typeof s==='string'&&s.length<=n&&!/[<>@\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]|https?:/i.test(s)
const usd=x=>Number.isSafeInteger(x)&&x>0&&x<=10000000
const ordered=v=>Array.isArray(v)&&v.every((n,i)=>usd(n)&&(!i||n>=v[i-1]))
const grade=x=>Object.values(x.records).reduce((n,r)=>n+Object.keys(r.states).length,0)
export function validMarket(x,today){
 if(!dt(x?.checked)||x.checked!==today)return false
 if(x.kind==='jobs'){
  const seen=new Set()
  return keys(x)==='checked eastern items kind'&&dt(x.eastern)&&[0,86400000].includes(Date.parse(today)-Date.parse(x.eastern))&&Array.isArray(x.items)&&x.items.length>0&&x.items.length<=4000&&x.items.every(r=>{
   if(keys(r)!=='city close name number open pay role schedule setting spec state'||typeof r.number!=='string'||
    !/^[1-9]\d{7,10}$/.test(r.number)||seen.has(r.number))return false
   seen.add(r.number)
   return field(r.name,100)&&!!r.name.trim()&&field(r.role,110)&&!!r.role.trim()&&field(r.city,80)&&
    states.includes(r.state)&&specialties.includes(r.spec)&&['','Inpatient','Outpatient','Mixed'].includes(r.setting)&&
    ['','Full-time','Part-time','Intermittent','Multiple Schedules'].includes(r.schedule)&&
    dt(r.open)&&dt(r.close)&&r.open<=x.eastern&&x.eastern<=r.close&&
    (r.pay===null||(ordered(r.pay)&&r.pay.length===2&&r.pay[0]>=10000&&r.pay[1]<=2000000))
  })
 }
 if(x.kind!=='wages'||keys(x)!=='checked kind records year'||!Number.isInteger(x.year)||x.year<2025||
    x.year>=Number(today.slice(0,4))||!x.records||Object.keys(x.records).length!==socs.length)return false
 return Object.entries(codes).every(([spec,soc])=>{
  const r=x.records[spec]
  return keys(r)==='US bounds mean soc states'&&r.soc===soc&&usd(r.mean)&&ordered(r.US)&&r.US.length===5&&
   Array.isArray(r.bounds)&&new Set(r.bounds).size===r.bounds.length&&r.bounds.every(st=>states.includes(st))&&
   !!keys(r.states)&&Object.entries(r.states).every(([st,v])=>states.includes(st)&&!r.bounds.includes(st)&&ordered(v)&&[3,5].includes(v.length))
 })&&grade(x)>=400
}
export const summary=x=>x?{checked:x.checked,count:x.kind==='jobs'?x.items.length:grade(x),...(x.year?{year:x.year}:{})}:null

// The hosted reader and the independent job enforce the same source contract.
export function acceptable(x,kind,today,old){
 if(x?.kind!==kind||!validMarket(x,x.checked)||x.checked>today)return false
 if(!old)return true
 return x.checked>=old.checked&&!(x.year<old.year)&&summary(x).count>=summary(old).count*.6
}
export const weekBefore=d=>new Date(Date.parse(d)-7*86400000).toISOString().slice(0,10)
