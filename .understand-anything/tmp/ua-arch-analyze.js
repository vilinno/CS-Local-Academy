const fs = require('fs');
const path = require('path');

function fail(message) {
  console.error(message);
  process.exit(1);
}

const [inputPath, outputPath] = process.argv.slice(2);
if (!inputPath || !outputPath) fail('Usage: node ua-arch-analyze.js <input.json> <output.json>');

try {
  const input = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  const fileNodes = input.fileNodes || [];
  const importEdges = input.importEdges || [];
  const allEdges = input.allEdges || [];
  const nodeById = new Map(fileNodes.map((node) => [node.id, node]));

  const segments = fileNodes.map((node) => String(node.filePath || '').replaceAll('\\', '/').split('/'));
  let prefixLength = 0;
  while (
    segments.length &&
    segments.every((parts) => parts.length > prefixLength + 1) &&
    segments.every((parts) => parts[prefixLength] === segments[0][prefixLength])
  ) prefixLength += 1;

  const hasAnyDirectory = segments.some((parts) => parts.length > prefixLength + 1);
  function flatGroup(node) {
    const name = String(node.filePath || node.name || '').toLowerCase();
    if (/(^|\/)(test_[^/]+\.py|[^/]+\.(test|spec)\.[^.]+|[^/]+_test\.go|[^/]+_spec\.rb)$/.test(name)) return 'test';
    if (/\.(json|jsonc|toml|ya?ml)$/.test(name) || /(^|\/)(cargo\.toml|go\.mod|gemfile|pom\.xml|build\.gradle|composer\.json)$/.test(name)) return 'config';
    if (/\.(md|rst)$/.test(name)) return 'documentation';
    return path.extname(name).replace(/^\./, '') || 'root';
  }
  function groupFor(node) {
    const parts = String(node.filePath || '').replaceAll('\\', '/').split('/');
    if (!hasAnyDirectory) return flatGroup(node);
    return parts.length > prefixLength + 1 ? parts[prefixLength] : 'root';
  }

  const directoryGroups = {};
  const nodeTypeGroups = {};
  const groupById = new Map();
  for (const node of fileNodes) {
    const group = groupFor(node);
    groupById.set(node.id, group);
    (directoryGroups[group] ||= []).push(node.id);
    (nodeTypeGroups[node.type] ||= []).push(node.id);
  }

  const fileFanIn = Object.fromEntries(fileNodes.map((node) => [node.id, 0]));
  const fileFanOut = Object.fromEntries(fileNodes.map((node) => [node.id, 0]));
  const interCounts = new Map();
  const groupAdjacency = Object.fromEntries(Object.keys(directoryGroups).map((g) => [g, { importsFrom: [], importedBy: [] }]));
  for (const edge of importEdges) {
    if (!nodeById.has(edge.source) || !nodeById.has(edge.target)) continue;
    fileFanOut[edge.source] += 1;
    fileFanIn[edge.target] += 1;
    const from = groupById.get(edge.source);
    const to = groupById.get(edge.target);
    const key = `${from}\u0000${to}`;
    interCounts.set(key, (interCounts.get(key) || 0) + 1);
  }
  const interGroupImports = [...interCounts.entries()]
    .map(([key, count]) => { const [from, to] = key.split('\u0000'); return { from, to, count }; })
    .sort((a, b) => b.count - a.count || a.from.localeCompare(b.from) || a.to.localeCompare(b.to));
  for (const item of interGroupImports) {
    if (item.from === item.to) continue;
    groupAdjacency[item.from].importsFrom.push(item.to);
    groupAdjacency[item.to].importedBy.push(item.from);
  }
  for (const item of Object.values(groupAdjacency)) {
    item.importsFrom = [...new Set(item.importsFrom)].sort();
    item.importedBy = [...new Set(item.importedBy)].sort();
  }

  const intraGroupDensity = {};
  for (const group of Object.keys(directoryGroups)) {
    let internalEdges = 0;
    let totalEdges = 0;
    for (const edge of importEdges) {
      const from = groupById.get(edge.source);
      const to = groupById.get(edge.target);
      if (from === group || to === group) totalEdges += 1;
      if (from === group && to === group) internalEdges += 1;
    }
    intraGroupDensity[group] = {
      internalEdges,
      totalEdges,
      density: totalEdges ? Number((internalEdges / totalEdges).toFixed(4)) : 0,
    };
  }

  const patterns = [
    [['routes','api','controllers','endpoints','handlers','serializers','controller','routers','blueprints'], 'api'],
    [['services','core','lib','domain','logic','signals','internal','composables','mailers','jobs','channels'], 'service'],
    [['models','db','data','persistence','repository','entities','migrations','entity','sql','database','schema'], 'data'],
    [['components','views','pages','ui','layouts','screens'], 'ui'],
    [['middleware','plugins','interceptors','guards'], 'middleware'],
    [['utils','helpers','common','shared','tools','pkg','templatetags'], 'utility'],
    [['config','constants','env','settings','management','commands'], 'config'],
    [['__tests__','test','tests','spec','specs','src/test/java'], 'test'],
    [['types','interfaces','schemas','contracts','dtos','dto','request','response'], 'types'],
    [['hooks'], 'hooks'], [['store','state','reducers','actions','slices'], 'state'],
    [['assets','static','public'], 'assets'], [['cmd','bin'], 'entry'],
    [['docs','documentation','wiki'], 'documentation'],
    [['deploy','deployment','infra','infrastructure','k8s','kubernetes','helm','charts','terraform','tf','docker'], 'infrastructure'],
    [['.github','.gitlab','.circleci'], 'ci-cd'],
  ];
  const patternMatches = {};
  function filePattern(node) {
    const p = String(node.filePath || '').replaceAll('\\', '/').toLowerCase();
    const base = path.posix.basename(p);
    if (/(^|\/)(test_[^/]+\.py|[^/]+\.(test|spec)\.[^.]+|[^/]+_test\.go|[^/]+_spec\.rb)$/.test(p)) return 'test';
    if (p.endsWith('.d.ts') || /\.(graphql|gql|proto)$/.test(p)) return 'types';
    if (base === 'dockerfile' || base.startsWith('docker-compose.') || /\.(tf|tfvars)$/.test(p) || base === 'makefile') return 'infrastructure';
    if (p.startsWith('.github/workflows/') || base === '.gitlab-ci.yml' || base === 'jenkinsfile') return 'ci-cd';
    if (/\.sql$/.test(p)) return 'data';
    if (/\.(md|rst)$/.test(p)) return 'documentation';
    if (['cargo.toml','go.mod','gemfile','pom.xml','build.gradle','composer.json'].includes(base)) return 'config';
    if (['wsgi.py','asgi.py'].includes(base)) return 'config';
    if (['main.rs','lib.rs','application.java','program.cs','config.ru','manage.py'].includes(base)) return 'entry';
    if (['index.ts','index.js','__init__.py'].includes(base)) return 'entry';
    return null;
  }
  for (const [group, ids] of Object.entries(directoryGroups)) {
    const lower = group.toLowerCase();
    const match = patterns.find(([names]) => names.includes(lower));
    if (match) patternMatches[group] = match[1];
    else {
      const counts = {};
      for (const id of ids) {
        const value = filePattern(nodeById.get(id));
        if (value) counts[value] = (counts[value] || 0) + 1;
      }
      const winner = Object.entries(counts).sort((a,b) => b[1]-a[1] || a[0].localeCompare(b[0]))[0];
      if (winner && winner[1] === ids.length) patternMatches[group] = winner[0];
    }
  }

  const cross = new Map();
  for (const edge of allEdges) {
    const source = nodeById.get(edge.source);
    const target = nodeById.get(edge.target);
    if (!source || !target || source.type === target.type) continue;
    const key = `${source.type}\u0000${target.type}\u0000${edge.type}`;
    cross.set(key, (cross.get(key) || 0) + 1);
  }
  const crossCategoryEdges = [...cross.entries()].map(([key, count]) => {
    const [fromType, toType, edgeType] = key.split('\u0000');
    return { fromType, toType, edgeType, count };
  }).sort((a,b) => b.count-a.count);

  const paths = fileNodes.map((node) => String(node.filePath || '').replaceAll('\\', '/'));
  const lowerPaths = paths.map((p) => p.toLowerCase());
  const infraFiles = paths.filter((p, i) => {
    const q = lowerPaths[i], b = path.posix.basename(q);
    return b === 'dockerfile' || b.startsWith('docker-compose.') || /\.(tf|tfvars)$/.test(q) ||
      q.startsWith('.github/workflows/') || b === '.gitlab-ci.yml' || b === 'jenkinsfile' ||
      /(^|\/)(k8s|kubernetes|helm|charts|terraform|infra|infrastructure)(\/|$)/.test(q);
  });
  const deploymentTopology = {
    hasDockerfile: lowerPaths.some((p) => path.posix.basename(p) === 'dockerfile'),
    hasCompose: lowerPaths.some((p) => path.posix.basename(p).startsWith('docker-compose.')),
    hasK8s: lowerPaths.some((p) => /(^|\/)(k8s|kubernetes|helm|charts)(\/|$)/.test(p)),
    hasTerraform: lowerPaths.some((p) => /\.(tf|tfvars)$/.test(p) || /(^|\/)terraform(\/|$)/.test(p)),
    hasCI: lowerPaths.some((p) => p.startsWith('.github/workflows/') || path.posix.basename(p) === '.gitlab-ci.yml' || path.posix.basename(p) === 'jenkinsfile'),
    infraFiles,
  };

  const dataPipeline = {
    schemaFiles: paths.filter((p) => /\.(sql|graphql|gql|proto)$/.test(p.toLowerCase()) || /schema/.test(path.posix.basename(p).toLowerCase())),
    migrationFiles: paths.filter((p) => /(^|\/)migrations?(\/|$)/.test(p.toLowerCase()) || /(^|\/)versions(\/|$)/.test(p.toLowerCase())),
    dataModelFiles: fileNodes.filter((n) => (n.tags || []).some((t) => /data-model|数据模型|orm/i.test(t)) || /(^|\/)(models?|db|database|storage)(\/|$)/.test(String(n.filePath).toLowerCase())).map((n) => n.filePath),
    apiHandlerFiles: fileNodes.filter((n) => (n.tags || []).some((t) => /api-handler|端点|路由/i.test(t)) || /(^|\/)(routes?|api|endpoints?)(\/|$)/.test(String(n.filePath).toLowerCase())).map((n) => n.filePath),
  };

  const groupsWithDocsSet = new Set();
  for (const node of fileNodes.filter((n) => n.type === 'document')) {
    const group = groupById.get(node.id);
    if (group) groupsWithDocsSet.add(group);
    const text = `${node.summary || ''} ${(node.tags || []).join(' ')}`.toLowerCase();
    for (const groupName of Object.keys(directoryGroups)) if (text.includes(groupName.toLowerCase())) groupsWithDocsSet.add(groupName);
  }
  const totalGroups = Object.keys(directoryGroups).length;
  const docCoverage = {
    groupsWithDocs: groupsWithDocsSet.size,
    totalGroups,
    coverageRatio: totalGroups ? Number((groupsWithDocsSet.size / totalGroups).toFixed(4)) : 0,
    undocumentedGroups: Object.keys(directoryGroups).filter((g) => !groupsWithDocsSet.has(g)),
  };

  const dependencyDirection = [];
  const groupNames = Object.keys(directoryGroups);
  for (let i=0; i<groupNames.length; i++) for (let j=i+1; j<groupNames.length; j++) {
    const a=groupNames[i], b=groupNames[j];
    const ab=interCounts.get(`${a}\u0000${b}`)||0, ba=interCounts.get(`${b}\u0000${a}`)||0;
    if (ab > ba) dependencyDirection.push({ dependent:a, dependsOn:b, count:ab, reverseCount:ba });
    else if (ba > ab) dependencyDirection.push({ dependent:b, dependsOn:a, count:ba, reverseCount:ab });
  }

  const nodeTypeCounts = Object.fromEntries(Object.entries(nodeTypeGroups).map(([k,v]) => [k,v.length]));
  const filesPerGroup = Object.fromEntries(Object.entries(directoryGroups).map(([k,v]) => [k,v.length]));
  const result = {
    scriptCompleted: true,
    commonPrefix: segments[0]?.slice(0, prefixLength).join('/') || '',
    directoryGroups, nodeTypeGroups, groupAdjacency, crossCategoryEdges,
    interGroupImports, intraGroupDensity, patternMatches,
    deploymentTopology, dataPipeline, docCoverage, dependencyDirection,
    fileStats: { totalFileNodes:fileNodes.length, filesPerGroup, nodeTypeCounts },
    fileFanIn, fileFanOut,
  };
  fs.writeFileSync(outputPath, `${JSON.stringify(result, null, 2)}\n`, 'utf8');
  console.log(JSON.stringify(result.fileStats));
} catch (error) {
  fail(error && error.stack ? error.stack : String(error));
}
