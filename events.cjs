const { ApiPromise, WsProvider } = require('@polkadot/api')
const address = process.env.FLOP_VALIDATOR
const fs = require('node:fs')

async function income(api, hash) {
  const events = await api.query.system.events.at(hash)
  const payouts = new Set()
  const fees = new Set()
  const claims = new Map()
  for (const {event:e,phase} of events) {
    const id = phase.toHex()
    if (e.section==='validators' && e.method==='ConsensusRewardDistributed') payouts.add(id)
    if (e.section==='transactionPayment' && e.method==='TransactionFeePaid') fees.add(id)
    if (e.section==='validators' && e.method==='InferenceFeesClaimed' && e.data[0].eq(address)) {
      claims.set(id,e.data[1].toString())
    }
  }
  const amounts = {}
  function add(key, value) {
    amounts[key] = (BigInt(amounts[key] || 0) + BigInt(value.toString())).toString()
  }
  for (const {event:e,phase} of events) {
    const id=phase.toHex()
    const [who, other, value] = e.data
    if (e.section==='validators' && e.method==='InferenceFeesClaimed' && who.eq(address)) add('inference', other)
    if (e.section==='transactionPayment' && e.method==='TransactionFeePaid' && who.eq(address)) add('paid',other)
    if (e.section!=='balances') continue
    if (e.method==='Transfer') {
      if (who.eq(address)) add('out',value)
      if (other.eq(address)) {
        if (claims.get(id)===value.toString()) claims.delete(id)
        else add('in',value)
      }
    }
    if (e.method==='Minted' && payouts.has(id) && who.eq(address)) add('consensus',other)
    if (e.method==='Deposit' && fees.has(id) && who.eq(address)) add('deposit',other)
  }
  return amounts
}

async function main() {
  const api = await ApiPromise.create({provider:new WsProvider('ws://'+process.argv[2]),noInitWarn:true})
  try {
    const tasks = JSON.parse(fs.readFileSync(0,'utf8'))
    for (const hash of tasks.epochs) {
      const at = await api.at(hash)
      const epoch = await at.call.babeApi.currentEpoch()
      const validators = await at.query.session.validators()
      if (validators.length!==epoch.authorities.length) throw Error('Authority count mismatch')
      console.log(JSON.stringify({start:epoch.startSlot.toNumber(),duration:epoch.duration.toNumber(),
        seed:epoch.randomness.toHex(),roster:validators.map(v=>v.toString())}))
    }
    for (const hash of tasks.changes) {
      console.log(JSON.stringify({hash,amounts:await income(api,hash)}))
    }
  } finally {await api.disconnect()}
}
main().catch(err=>{console.error(err.message.slice(0,160));process.exitCode=1})
