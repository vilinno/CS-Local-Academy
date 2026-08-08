const fs = require('fs');
const path = require('path');

const [inputPath, outputPath] = process.argv.slice(2);
if (!inputPath || !outputPath) {
  console.error('Usage: node ua-tour-analyze.js <input> <output>');
  process.exit(1);
}

try {
  const input = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  const nodes = input.nodes || [];
  const edges = input.edges || [];
  const layers = input.layers || [];
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const fanIn = new Map(nodes.map((node) => [node.id, 0]));
  const fanOut = new Map(nodes.map((node) => [node.id, 0]));
  for (const edge of edges) {
    if (fanOut.has(edge.source)) fanOut.set(edge.source, fanOut.get(edge.source) + 1);
    if (fanIn.has(edge.target)) fanIn.set(edge.target, fanIn.get(edge.target) + 1);
  }
  const rank = (counts, field) => [...counts.entries()]
    .map(([id, value]) => ({ id, [field]: value, name: byId.get(id)?.name || id }))
    .sort((a, b) => b[field] - a[field] || a.id.localeCompare(b.id))
    .slice(0, 20);
  const fanInRanking = rank(fanIn, 'fanIn');
  const fanOutRanking = rank(fanOut, 'fanOut');
  const outValues = [...fanOut.values()].sort((a, b) => b - a);
  const inValues = [...fanIn.values()].sort((a, b) => a - b);
  const topOutThreshold = outValues[Math.max(0, Math.ceil(outValues.length * 0.1) - 1)] ?? Infinity;
  const lowInThreshold = inValues[Math.max(0, Math.ceil(inValues.length * 0.25) - 1)] ?? -1;
  const entryNames = new Set(['index.ts','index.js','main.ts','main.js','app.ts','app.js','server.ts','server.js','mod.rs','main.go','main.py','main.rs','manage.py','app.py','wsgi.py','asgi.py','run.py','__main__.py','application.java','program.cs','config.ru','index.php','app.swift','application.kt','main.cpp','main.c']);
  const entryPointCandidates = nodes.map((node) => {
    const filePath = (node.filePath || '').replace(/\\/g, '/');
    const name = (node.name || path.posix.basename(filePath)).toLowerCase();
    const parts = filePath.split('/').filter(Boolean);
    let score = 0;
    if (node.type === 'file') {
      if (entryNames.has(name)) score += 3;
      if (parts.length <= 2) score += 1;
      if ((fanOut.get(node.id) || 0) >= topOutThreshold) score += 1;
      if ((fanIn.get(node.id) || 0) <= lowInThreshold) score += 1;
    } else if (node.type === 'document') {
      if (filePath.toLowerCase() === 'readme.md') score += 5;
      else if (parts.length === 1 && name.endsWith('.md')) score += 2;
    }
    return { id: node.id, score, name: node.name, summary: node.summary || '' };
  }).filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score || a.id.localeCompare(b.id)).slice(0, 5);

  const codeStart = entryPointCandidates.find((item) => byId.get(item.id)?.type === 'file');
  const allowed = new Set(['imports', 'calls']);
  const adjacency = new Map();
  for (const edge of edges) {
    if (!allowed.has(edge.type) || !byId.has(edge.source) || !byId.has(edge.target)) continue;
    if (!adjacency.has(edge.source)) adjacency.set(edge.source, []);
    adjacency.get(edge.source).push(edge.target);
  }
  for (const targets of adjacency.values()) targets.sort();
  const order = [];
  const depthMap = {};
  if (codeStart) {
    const queue = [codeStart.id];
    depthMap[codeStart.id] = 0;
    while (queue.length) {
      const current = queue.shift();
      order.push(current);
      for (const target of adjacency.get(current) || []) {
        if (depthMap[target] !== undefined) continue;
        depthMap[target] = depthMap[current] + 1;
        queue.push(target);
      }
    }
  }
  const byDepth = {};
  for (const id of order) (byDepth[String(depthMap[id])] ||= []).push(id);

  const compact = (node) => ({ id: node.id, name: node.name, type: node.type, summary: node.summary || '' });
  const nonCodeFiles = {
    documentation: nodes.filter((node) => node.type === 'document').map(compact),
    infrastructure: nodes.filter((node) => ['service','pipeline','resource'].includes(node.type)).map(compact),
    data: nodes.filter((node) => ['table','schema','endpoint'].includes(node.type)).map(compact),
    config: nodes.filter((node) => node.type === 'config').map(compact),
  };

  const mutualPairs = [];
  const directed = new Set(edges.filter((edge) => allowed.has(edge.type)).map((edge) => `${edge.source}\u0000${edge.target}`));
  for (const edge of edges) {
    if (!allowed.has(edge.type) || edge.source >= edge.target) continue;
    if (directed.has(`${edge.target}\u0000${edge.source}`)) mutualPairs.push([edge.source, edge.target]);
  }
  const clusters = mutualPairs.map((pair) => {
    const members = new Set(pair);
    let changed = true;
    while (changed && members.size < 5) {
      changed = false;
      for (const node of nodes) {
        if (members.has(node.id)) continue;
        let connections = 0;
        for (const member of members) {
          if (directed.has(`${node.id}\u0000${member}`) || directed.has(`${member}\u0000${node.id}`)) connections++;
        }
        if (connections >= 2) { members.add(node.id); changed = true; if (members.size >= 5) break; }
      }
    }
    let edgeCount = 0;
    for (const edge of edges) if (members.has(edge.source) && members.has(edge.target)) edgeCount++;
    return { nodes: [...members].sort(), edgeCount };
  }).sort((a, b) => b.edgeCount - a.edgeCount || a.nodes.join().localeCompare(b.nodes.join()));
  const uniqueClusters = [];
  const seenClusters = new Set();
  for (const cluster of clusters) {
    const key = cluster.nodes.join('|');
    if (!seenClusters.has(key)) { seenClusters.add(key); uniqueClusters.push(cluster); }
    if (uniqueClusters.length >= 10) break;
  }

  const nodeSummaryIndex = Object.fromEntries(nodes.map((node) => [node.id, {
    name: node.name,
    type: node.type,
    summary: node.summary || '',
  }]));
  const result = {
    scriptCompleted: true,
    entryPointCandidates,
    fanInRanking,
    fanOutRanking,
    bfsTraversal: { startNode: codeStart?.id || null, order, depthMap, byDepth },
    nonCodeFiles,
    clusters: uniqueClusters,
    layers: { count: layers.length, list: layers.map(({ id, name, description }) => ({ id, name, description })) },
    nodeSummaryIndex,
    totalNodes: nodes.length,
    totalEdges: edges.length,
  };
  fs.writeFileSync(outputPath, JSON.stringify(result, null, 2) + '\n');
} catch (error) {
  console.error(error.stack || String(error));
  process.exit(1);
}
