import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createModel} from './model/model.mjs'
for (const example of ['regions','enterprise']) {
  const config = () => JSON.parse(readFileSync(new URL('./examples/'+example+'.json',import.meta.url)))
  test(example+' membership changes effective grants',()=>{
    const c=config(), initial=createModel(c)
    assert.equal(initial.can('agent-d11','r1','act'),true)
    c.relations.find(r=>r.type==='member' && r.from==='d11').to='u2'
    const moved=createModel(c)
    assert.equal(moved.can('agent-d11','r1','act'),false)
    assert.equal(moved.can('agent-d11','r2','review'),true)
  })
  test(example+' shared budget counted once',()=>{
    assert.equal(createModel(config()).budget(['d11','d21','d11']),100)
    assert.equal(createModel(config()).budget(['u1','u2','d11']),100)
  })
  test(example+' private and environment field isolation',()=>{
    const c=config()
    c.environment.information.secret='hidden'
    const m=createModel(c)
    assert.deepEqual(m.read('agent-d21').private,{estimate:21})
    const other=m.read('agent-d11','agent-d21')
    assert.equal('private' in other,false)
    assert.equal('task' in other,false)
    assert.deepEqual(m.read('agent-d11').information,{period:1})
    assert.throws(()=>m.read('unknown'))
  })
  test(example+' add and remove agent through configuration',()=>{
    const c=config()
    c.agents.push({...c.agents[0],id:'partner-agent',entity:'partner'})
    const expanded=createModel(c)
    assert.equal(expanded.roster().length,5)
    assert.equal(expanded.can('partner-agent','r1','act'),false)
    c.agents=c.agents.filter(a=>a.entity!=='d11')
    assert.equal(createModel(c).roster().length,4)
    assert.throws(()=>createModel(c).read('agent-d11'))
  })
}
