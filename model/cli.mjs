import {readFileSync} from 'node:fs'
import {createModel} from './model.mjs'
try {
  const [command,file,...args] = process.argv.slice(2)
  const model = createModel(JSON.parse(readFileSync(file,'utf8')))
  const handlers = {
    validate:()=>({valid:true,agents:model.roster()}),
    read:()=>model.read(...args),
    can:()=>model.can(...args),
    budget:()=>model.budget(args),
    allocations:()=>model.allocations()
  }
  if (!Object.hasOwn(handlers,command)) throw new Error('Unknown command')
  console.log(JSON.stringify(handlers[command](),null,2))
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
