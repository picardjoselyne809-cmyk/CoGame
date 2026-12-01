import { execFile } from 'node:child_process'
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const root = fileURLToPath(new URL('../', import.meta.url))
process.chdir(root)
const component = process.argv[2] || '3d-letter-swap-tw'
const components = {
  '3d-letter-swap-tw': { pattern: /letter.*swap|swap.*letter/i, exportPattern: /swap/i, adapter: 'letter-swap.ts' },
  'custom-cursor-tw': { pattern: /custom.*cursor|cursor.*custom/i, exportPattern: /cursor/i, adapter: 'custom-cursor.ts' },
  'ghost-type-tw': { pattern: /ghost.*type|type.*ghost/i, exportPattern: /ghost/i, adapter: 'ghost-type.ts' },
}
const selection = components[component]
if (!selection) throw new Error('不支持的组件。允许：'+Object.keys(components).join('、'))
if (existsSync('.env.local')) process.loadEnvFile('.env.local')
const license = process.env.REACTBITS_LICENSE_KEY
if (!license) {
  console.error('未找到 REACTBITS_LICENSE_KEY。请在根目录 .env.local 或进程环境中配置后重试。不要使用 VITE_ 前缀。')
  process.exit(1)
}

// Run the requested CLI without exposing the license in command arguments/logs.
const args = ['--yes', 'shadcn@latest', 'add', `@reactbits-starter/${component}`, '--yes']
const invocation = process.platform === 'win32'
  ? { command: process.env.ComSpec || 'cmd.exe', args: ['/d', '/s', '/c', `npx.cmd ${args.join(' ')}`] }
  : { command: 'npx', args }
await new Promise((resolve, reject) => {
  execFile(invocation.command, invocation.args, { cwd: root, env: process.env, maxBuffer: 4 * 1024 * 1024 }, (error, stdout, stderr) => {
    const sanitize = value => value.split(license).join('[REDACTED]')
    if (stdout) process.stdout.write(sanitize(stdout))
    if (stderr) process.stderr.write(sanitize(stderr))
    if (error) reject(new Error('React Bits 安装失败；现有组件入口保持不变。请检查许可证及网络。'))
    else resolve()
  })
})

function files(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
    const name = path.join(directory, entry.name)
    return entry.isDirectory() ? files(name) : [name]
  })
}
const candidates = files(path.join(root, 'src/components')).filter(file =>
  /\.tsx$/.test(file) && selection.pattern.test(path.basename(file)) &&
  !path.basename(file).startsWith('local-'),
)
if (candidates.length !== 1) {
  throw new Error(`组件已下载，但无法唯一确定官方组件文件；请检查 src/components 并手动更新 ${selection.adapter}。`)
}
const file = candidates[0]
const source = ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
const modulePath = './' + path.relative(path.join(root, 'src/components'), file).replaceAll('\\', '/').replace(/\.tsx$/, '')
let statement
if (source.statements.some(node => ts.isExportAssignment(node) || ts.getModifiers(node)?.some(mod => mod.kind === ts.SyntaxKind.DefaultKeyword))) {
  statement = `export { default } from '${modulePath}'`
} else {
  const names = source.statements.filter(node => ts.getModifiers(node)?.some(mod => mod.kind === ts.SyntaxKind.ExportKeyword))
    .flatMap(node => ts.isFunctionDeclaration(node) ? [node.name?.text] : ts.isVariableStatement(node)
      ? node.declarationList.declarations.map(decl => ts.isIdentifier(decl.name) ? decl.name.text : undefined) : [])
    .filter(name => name && selection.exportPattern.test(name))
  if (names.length !== 1) throw new Error(`请根据官方导出名称手动更新 src/components/${selection.adapter}。`)
  statement = `export { ${names[0]} as default } from '${modulePath}'`
}
writeFileSync(`src/components/${selection.adapter}`, `// Installed from the licensed React Bits registry.\n${statement}\n`)
console.log('官方组件已接入页面。请运行 npm run build 和 npm run test:welcome 验证。')
