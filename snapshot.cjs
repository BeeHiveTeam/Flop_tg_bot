const { ApiPromise, WsProvider } = require('@polkadot/api')
const address = process.env.FLOP_VALIDATOR
async function snapshot(){
  const api=await ApiPromise.create({provider:new WsProvider('ws://'+process.argv[2]),noInitWarn:true})
  try {
    if(api.genesisHash.toHex()!=='0x918abd58fb16306b30ef3886514cfaebffecb4de43e82b6f8ec4795c43cfd800') throw Error('Wrong network')
    const hash=await api.rpc.chain.getFinalizedHead()
    const at=await api.at(hash)
    const {query:q}=at
    const [head,health,version,validators,sponsored,minimum,stake,jailed,account,stamp,seat]=await Promise.all([
      api.rpc.chain.getHeader(hash),api.rpc.system.health(),api.rpc.system.version(),q.session.validators(),
      q.validators.sponsoredStakeByValidator(address), q.validators.minimumValidatorStake(),q.validators.validators(address),
      q.validators.jailed(address),q.system.account(address),q.timestamp.now(),q.validators.inferenceFeeSeats(address)
    ])
    const info=stake.unwrapOr(null)
    let daAudit=null
    try {
      const d=q.daRegistry
      const [issued,passed,missed,enacted,history,blacklist,load]=await Promise.all([
        d.totalAuditsIssued(),d.totalAuditsPassed(),d.totalAuditsMissed(),d.totalAuditSlashesEnacted(),
        q.validators.slashingHistory(address),q.validators.blacklist(address),
        // providerLoad is optional. Its absence must not hide sanctions.
        typeof d.providerLoad==='function'
          ? Promise.resolve().then(()=>d.providerLoad(address)).catch(()=>null) : null
      ])
      daAudit={issued:issued.toString(),passed:passed.toString(),missed:missed.toString(),
        enacted:enacted.toString(),sanctions:history.length,blacklisted:blacklist.isSome,
        bytes:load?.toString()??null,score:info?.performanceScore?.toString()??'—'}
    } catch { daAudit=null }
    const committee=await q.aleph.currentCommittee()
    const session=await q.session.currentIndex()
    let babe=null
    try {
      babe=await require('./babe.cjs').rotation(at,address,validators,session.toNumber(),stamp.toNumber()/1000)
    } catch { /* Keep RPC health, stake and DA checks available. */ }
    const credits=await q.validators.inferenceFeeCredits(address)
    const vouchers=[]
    const campaign=(await q.campaign.campaign()).toJSON()
    for(const id of campaign?.active?.deployment?.instruments || []) {
      const instrument=await q.ledger.instruments(id)
      const holding=await q.assets.account(id,address)
      vouchers.push({source:instrument.unwrap().source.toString(),units:holding.isSome?holding.unwrap().balance.toString():'0'})
    }
    let reference=null
    const remote=new WsProvider('wss://testnet.flop.network',false)
    let stage='connect', referenceFailure=null
    // Node's native WebSocket emits a generic error for a rejected handshake.
    const headers=require('node:diagnostics_channel').channel('undici:request:headers')
    const onHeaders=({request,response})=>{
      if(request.origin==='https://testnet.flop.network' && response.statusCode>=400)
        referenceFailure='http_'+response.statusCode
    }
    const compare=async()=>{
      remote.on('error',error=>{
        const status=/Unexpected server response: (\d{3})/.exec(error?.message || '')
        referenceFailure ||= status ? 'http_'+status[1] : stage+'_socket'
      })
      await remote.connect()
      await remote.isReady
      stage='finalized_head'
      const tip=await remote.send('chain_getFinalizedHead',[])
      if(!/^0x[0-9a-f]{64}$/.test(tip)) throw Error('Invalid finalized head')
      stage='header'
      const number=(await remote.send('chain_getHeader',[tip])).number
      if(!/^0x[0-9a-f]+$/i.test(number)) throw Error('Invalid header')
      const height=Number(number)
      if(!Number.isSafeInteger(height)) throw Error('Invalid height')
      const common=Math.min(head.number.toNumber(),height)
      stage='local_hash'
      const localHash=await api.rpc.chain.getBlockHash(common)
      stage='public_hash'
      const publicHash=await remote.send('chain_getBlockHash',[common])
      if(!/^0x[0-9a-f]{64}$/.test(publicHash)) throw Error('Invalid reference')
      return {height,common,match:localHash.toHex()===publicHash}
    }
    let timer
    try {
      headers.subscribe(onHeaders)
      reference=await Promise.race([compare(),new Promise(resolve=>{timer=setTimeout(()=>resolve(null),8000)})])
      if(!reference) referenceFailure ||= stage+'_timeout'
    } catch {referenceFailure ||= stage+'_error'}
    finally {
      headers.unsubscribe(onHeaders)
      clearTimeout(timer)
      await remote.disconnect().catch(()=>{})
    }
    console.log(JSON.stringify({babe,reference,referenceFailure:reference ? null : referenceFailure,vouchers,daAudit,session:session.toNumber(),committeeSize:committee.length,
      member:committee.some(v=>v.eq(address)),validatorCount:validators.length,credits:credits.isSome?credits.unwrap().toString():'0',
      block:head.number.toNumber(),timestamp:stamp.toNumber()/1000,version:version.toString(),
      peers:health.peers.toNumber(),sync:health.isSyncing.isTrue,active:validators.some(v=>v.eq(address)),jailed:jailed.isSome,
      sponsored:sponsored.toString(),minimum:minimum.toString(),stake:info?.totalStake.toString()||'0',
      balance:account.data.free.toString(),qualified:seat.toJSON()?.qualified===true}))
  } finally {await api.disconnect()}
}
snapshot().catch(e=>{console.error(e.message);process.exitCode=1})
