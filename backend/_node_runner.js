// Node 调用桥：从 stdin 读 JSON 参数，调用 iFinD skill 的 call-node.js，向 stdout 输出一行 JSON
const { call } = require(process.env.IFIND_CALL_NODE || './call-node.js');

let buf = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => { buf += chunk; });
process.stdin.on('end', async () => {
  try {
    const req = JSON.parse(buf);
    const r = await call(req.serverType, req.toolName, req.params);
    process.stdout.write(JSON.stringify(r));
  } catch (e) {
    process.stdout.write(JSON.stringify({ ok: false, error: String(e && e.message || e) }));
  }
});
