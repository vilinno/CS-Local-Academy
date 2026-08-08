const fs = require('fs');
const path = require('path');

const root = process.argv[2];
const intermediate = path.join(root, '.understand-anything', 'intermediate');
const graph = JSON.parse(fs.readFileSync(path.join(intermediate, 'assembled-graph.json'), 'utf8').replace(/^\uFEFF/, ''));
const scan = JSON.parse(fs.readFileSync(path.join(intermediate, 'scan-result.json'), 'utf8').replace(/^\uFEFF/, ''));
const layers = JSON.parse(fs.readFileSync(path.join(intermediate, 'layers.json'), 'utf8').replace(/^\uFEFF/, ''));
const tour = JSON.parse(fs.readFileSync(path.join(intermediate, 'tour.json'), 'utf8').replace(/^\uFEFF/, ''));
const commit = process.argv[3];

const output = {
  version: '1.0.0',
  project: {
    name: scan.name,
    languages: scan.languages,
    frameworks: scan.frameworks,
    description: scan.description,
    analyzedAt: new Date().toISOString(),
    gitCommitHash: commit,
  },
  nodes: graph.nodes,
  edges: graph.edges,
  layers,
  tour,
};

fs.writeFileSync(path.join(intermediate, 'assembled-graph.json'), JSON.stringify(output, null, 2) + '\n');

