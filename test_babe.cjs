const assert = require('node:assert/strict')
const {roster,rotation,epochRecord}=require('./babe.cjs')
const num=n=>({toNumber:()=>n})
function epoch(keys,t=3600) {
 return {startSlot:num(t),duration:num(3600),authorities:keys.map(k=>[{toHex:()=>k}])}
}
async function test(){
 const owners={a:'alice',b:'bob',c:'chris',d:'alice'}
 const multi=async keys=>keys.map(([type,k])=>{
   assert.equal(type,'0x62616265')
   return {isSome:!!owners[k],unwrap:()=>owners[k]}
 })
 const at={query:{session:{keyOwner:{multi}}},call:{babeApi:{
  currentEpoch:async()=>epoch(['b','a']),nextEpoch:async()=>epoch(['c'],7200)
 }}}
 const active=Object.values(owners).slice(0,3)
 assert.deepEqual(await roster(at,epoch(['b','a']),active),['bob','alice'])
 await assert.rejects(roster(at,epoch(['a','d']),active),/Ambiguous/)
 await assert.rejects(roster(at,epoch(['x']),active),/Unresolved/)
 await assert.rejects(roster(at,epoch(['c']),active.slice(0,2)),/outside/)
 await assert.rejects(roster(at,epoch([]),active),/Empty/)
 assert.deepEqual(await roster(at,epoch(['b','a']),active.slice(0,2)),['bob','alice'])
 const short={query:{session:{keyOwner:{multi:async()=>[]}}}}
 await assert.rejects(roster(short,epoch(['a']),active),/Incomplete/)
 const addresses=Array.from({length:485},(_,i)=>'member'+i)
 const historical={
   first:{session:668,count:481,offset:10},
   second:{session:670,count:485,offset:20},
   wide:{session:500,count:481,offset:0}
 }
 const seen=[]
 const api={at:async hash=>{
   seen.push(hash)
   const {session,count,offset}=historical[hash]
   const keys=addresses.slice(0,hash==='wide'?130:32).map((_,i)=>i)
   return {
     call:{babeApi:{currentEpoch:async()=>({...epoch(keys),randomness:{toHex:()=>'0x00'}})}},
     query:{session:{
       currentIndex:async()=>num(session),
       validators:async()=>addresses.slice(0,count),
       keyOwner:{multi:async batch=>{
         assert.ok(batch.length<=64)
         return batch.map(([type,k])=>{
           assert.equal(type,'0x62616265')
           return {isSome:true,unwrap:()=>addresses[k+offset]}
         })
       }}
     }}
   }
 }}
 const first=await epochRecord(api,'first')
 const second=await epochRecord(api,'second')
 assert.equal(first.session,668)
 assert.equal(second.session,670)
 assert.deepEqual(first.roster,addresses.slice(10,42))
 assert.deepEqual(second.roster,addresses.slice(20,52))
 assert.deepEqual((await epochRecord(api,'wide')).roster,addresses.slice(0,130))
 assert.deepEqual(seen,['first','second','wide'])
 const r=await rotation(at,'chris',active,5,3601)
 assert.equal(r.current.assigned,false)
 assert.equal(r.next.index,0)
 assert.equal(r.next.session,6)
 await assert.rejects(rotation(at,'chris',active,5,7200),/time base/)
 at.call.babeApi.nextEpoch=async()=>epoch(['x'],7200)
 const partial=await rotation(at,'alice',active,5,3602)
 assert.equal(partial.current.index,1)
 assert.equal(partial.next,null)
 console.log('BABE order, subset, unknown, duplicate, clock and next-session checks passed')
}
test().catch(err=>{console.error(err);process.exitCode=1})
