const { ApiPromise, WsProvider } = require('@polkadot/api')
const address = process.env.FLOP_VALIDATOR
async function snapshot(){
  const api=await ApiPromise.create({provider:new WsProvider('ws://'+process.argv[2]),noInitWarn:true})
  try {
    if(api.genesisHash.toHex()!=='0x918abd58fb16306b30ef3886514cfaebffecb4de43e82b6f8ec4795c43cfd800') throw Error('Wrong network')
    const hash=await api.rpc.chain.getFinalizedHead()
    const {query:q}=await api.at(hash)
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
        q.validators.slashingHistory(address),q.validators.blacklist(address),d.providerLoad(address)
      ])
      daAudit={issued:issued.toString(),passed:passed.toString(),missed:missed.toString(),
        enacted:enacted.toString(),sanctions:history.length,blacklisted:blacklist.isSome,
        bytes:load.toString(),score:info?.performanceScore?.toString()??'—'}
    } catch { daAudit=null }
    const committee=await q.aleph.currentCommittee()
    const session=await q.session.currentIndex()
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
    const compare=async()=>{
      await remote.connect()
      await remote.isReady
      const tip=await remote.send('chain_getFinalizedHead',[])
      const height=parseInt((await remote.send('chain_getHeader',[tip])).number,16)
      const common=Math.min(head.number.toNumber(),height)
      const localHash=await api.rpc.chain.getBlockHash(common)
      const publicHash=await remote.send('chain_getBlockHash',[common])
      if(!/^0x[0-9a-f]{64}$/.test(publicHash)) throw Error('Invalid reference')
      return {height,common,match:localHash.toHex()===publicHash}
    }
    let timer
    try {
      reference=await Promise.race([compare(),new Promise(resolve=>{timer=setTimeout(()=>resolve(null),8000)})])
    } catch {reference=null}
    finally {clearTimeout(timer); await remote.disconnect().catch(()=>{})}
    console.log(JSON.stringify({reference,vouchers,daAudit,session:session.toNumber(),committeeSize:committee.length,
      member:committee.some(v=>v.eq(address)),validatorCount:validators.length,credits:credits.isSome?credits.unwrap().toString():'0',
      block:head.number.toNumber(),timestamp:stamp.toNumber()/1000,version:version.toString(),
      peers:health.peers.toNumber(),sync:health.isSyncing.isTrue,active:validators.some(v=>v.eq(address)),jailed:jailed.isSome,
      sponsored:sponsored.toString(),minimum:minimum.toString(),stake:info?.totalStake.toString()||'0',
      balance:account.data.free.toString(),qualified:seat.toJSON()?.qualified===true}))
  } finally {await api.disconnect()}
}
snapshot().catch(e=>{console.error(e.message);process.exitCode=1})
