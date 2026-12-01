function check(ok, message) {
  if (!ok) throw new Error(message)
}
function list(x, label) {
  check(Array.isArray(x), 'Expected list: ' + label)
  return x
}
function strings(x, label) {
  return list(x, label).every(v => typeof v === 'string' && v.trim()) || check(false, 'Invalid ' + label)
}
function record(x) {
  return x !== null && typeof x === 'object' && !Array.isArray(x)
}
export function createModel(input) {
  const c = structuredClone(input)
  const entities = new Map(), agents = new Map()
  const id = x => typeof x === 'string' && !!x.trim()
  for (const kind of ['regions', 'units', 'parties']) {
    for (const e of list(c[kind], kind)) {
      check(id(e.id) && id(e.name) && !entities.has(e.id), 'Invalid or duplicate entity: ' + e.id)
      entities.set(e.id, {kind, id:e.id, name:e.name})
    }
  }
  const kind = x => entities.get(x)?.kind
  const relations = list(c.relations, 'relations')
  for (const r of relations) {
    check(kind(r.from) && kind(r.to) && r.from !== r.to, 'Invalid endpoints')
    const valid = {
      member: kind(r.from) !== 'regions' && kind(r.to) === 'units',
      located: kind(r.from) !== 'regions' && kind(r.to) === 'regions',
      parentRegion: kind(r.from) === 'regions' && kind(r.to) === 'regions',
      collaborates: true,
      grant: kind(r.to) !== 'regions' && id(r.permission)
    }
    check(Object.hasOwn(valid,r.type) && valid[r.type], 'Invalid relation: ' + r.type)
  }
  function ancestors(start, type) {
    const seen = new Set(), pending = [start]
    while (pending.length) {
      const cur = pending.pop()
      if (seen.has(cur)) continue
      seen.add(cur)
      for (const r of relations.filter(r => r.from === cur && r.type === type)) {
        check(r.to !== start, 'Cyclic hierarchy: ' + start)
        pending.push(r.to)
      }
    }
    return seen
  }
  for (const e of entities.values()) ancestors(e.id, e.kind === 'regions' ? 'parentRegion' : 'member')
  check(record(c.environment?.information), 'Missing environment information')
  for (const a of list(c.agents, 'agents')) {
    check(id(a.id) && !agents.has(a.id) && ['units','parties'].includes(kind(a.entity)), 'Invalid agent: ' + a.id)
    strings(a.duties,'duties')
    strings(a.visible,'visible')
    check(a.visible.every(k => Object.hasOwn(c.environment.information,k)), 'Unknown visible field')
    check(record(a.private) && record(a.task), 'Invalid role fields')
    for (const k of ['goals','resources','actions','constraints']) list(a.task[k], k)
    agents.set(a.id,a)
  }
  const pools = new Map()
  for (const p of list(c.environment.budgets,'budgets')) {
    check(id(p.id) && !pools.has(p.id) && Number.isSafeInteger(p.amount) && p.amount >= 0,'Invalid budget')
    strings(p.users,'users')
    check(p.users.every(x=>kind(x)), 'Unknown budget user')
    pools.set(p.id,p)
  }
  for (const f of list(c.environment.allocations,'allocations')) {
    check(kind(f.bearer) && kind(f.beneficiary) && id(f.item),'Invalid cost or benefit assignment')
  }
  function role(x) {
    check(agents.has(x),'Unknown agent: ' + x)
    return agents.get(x)
  }
  function grants(x) {
    const org = ancestors(role(x).entity,'member')
    return relations.filter(r => r.type === 'grant' && org.has(r.to))
  }
  return {
    can(x, issuer, permission) { return grants(x).some(r=>r.from===issuer && r.permission===permission) },
    read(viewer,target=viewer) {
      const observer = role(viewer), a = role(target)
      const result = {id:a.id, entity:entities.get(a.entity), duties:a.duties,
        relations:relations.filter(r=>r.from===a.entity || r.to===a.entity),
        permissions:grants(target)}
      if (viewer===target) Object.assign(result,{private:a.private,task:a.task,visible:a.visible,
        information:Object.fromEntries(observer.visible.map(k=>[k,c.environment.information[k]]))})
      return structuredClone(result)
    },
    budget(entityIds) {
      strings(entityIds,'entityIds')
      check(entityIds.every(x=>kind(x)), 'Unknown budget scope')
      const scope = new Set(entityIds)
      const inScope = x => [...ancestors(x,'member')].some(unit=>scope.has(unit))
      const total = [...pools.values()].filter(p=>p.users.some(inScope)).reduce((s,p)=>s+p.amount,0)
      check(Number.isSafeInteger(total),'Budget exceeds safe integer range')
      return total
    },
    allocations() { return structuredClone(c.environment.allocations) },
    roster() { return [...agents.keys()] }
  }
}
