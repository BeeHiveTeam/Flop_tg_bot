'use strict'

// BABE header indices address this ordered list, never session.validators.
async function roster(at, epoch, active) {
  const keys = epoch.authorities.map(([key]) => ['0x62616265', key.toHex()])
  if (!keys.length) throw Error('Empty BABE set')
  const owners = []
  for (let i = 0; i < keys.length; i += 64) {
    const slice = keys.slice(i, i + 64)
    const batch = await at.query.session.keyOwner.multi(slice)
    if (batch.length !== slice.length) throw Error('Incomplete BABE key lookup')
    for (const opt of batch) {
      if (!opt.isSome) throw Error('Unresolved BABE key')
      owners.push(opt.unwrap().toString())
    }
  }
  if (new Set(owners).size !== keys.length)
    throw Error('Ambiguous BABE author order')
  if (active) {
    const members = new Set(active.map(x => x.toString()))
    if (owners.some(x => !members.has(x))) throw Error('Author outside session')
  }
  return owners
}

async function epochRecord(api, hash) {
  const at = await api.at(hash)
  const [epoch, active, session] = await Promise.all([
    at.call.babeApi.currentEpoch(), at.query.session.validators(), at.query.session.currentIndex()
  ])
  return {
    start: epoch.startSlot.toNumber(), duration: epoch.duration.toNumber(),
    seed: epoch.randomness.toHex(), session: session.toNumber(),
    roster: await roster(at, epoch, active)
  }
}

async function rotation(at, address, active, session, timestamp) {
  const describe = async (epoch, current) => {
    const owners = await roster(at, epoch, current ? active : null)
    const index = owners.indexOf(address)
    return {session: session + (current ? 0 : 1), start: epoch.startSlot.toNumber(),
      duration: epoch.duration.toNumber(), count: owners.length, assigned: index >= 0,
      index: index >= 0 ? index : null}
  }
  const current = await describe(await at.call.babeApi.currentEpoch(), true)
  // FLOP Testnet uses 1 s slots. Never present a countdown on an incompatible clock.
  if (!(current.start <= timestamp && timestamp < current.start + current.duration))
    throw Error('Unsupported BABE time base')
  let next = null
  try {
    const future = await describe(await at.call.babeApi.nextEpoch(), false)
    if (future.start === current.start + current.duration && future.duration > 0) next = future
  } catch { /* Unknown future membership must not erase the current assignment. */ }
  return {current, next}
}

module.exports = {roster, rotation, epochRecord}
