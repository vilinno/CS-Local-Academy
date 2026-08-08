const fs = require('fs');
const path = require('path');

const root = process.argv[2];
const commit = process.argv[3];
const uaRoot = path.join(root, '.understand-anything');
const intermediate = path.join(uaRoot, 'intermediate');
const graph = JSON.parse(fs.readFileSync(path.join(intermediate, 'assembled-graph.json'), 'utf8').replace(/^\uFEFF/, ''));
const scan = JSON.parse(fs.readFileSync(path.join(intermediate, 'scan-result.json'), 'utf8').replace(/^\uFEFF/, ''));

fs.writeFileSync(path.join(uaRoot, 'knowledge-graph.json'), JSON.stringify(graph, null, 2) + '\n');
fs.writeFileSync(path.join(intermediate, 'fingerprint-input.json'), JSON.stringify({
  projectRoot: root,
  sourceFilePaths: scan.files.map(file => file.path),
  gitCommitHash: commit,
}, null, 2) + '\n');
