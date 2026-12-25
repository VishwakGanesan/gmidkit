// Reads {file, queries} on stdin and prints size() for each query. Used by test_dashboard.py.
const core = require("../src/gmidkit/web/core.js");
let text = "";
process.stdin.on("data", d => text += d).on("end", async () => {
  const { file, queries, choose } = JSON.parse(text);
  const table = await core.decode(file);
  console.log(JSON.stringify({ sizes: queries.map(q => core.size(table, q)), rows: core.chooseL(table, choose) }));
});
